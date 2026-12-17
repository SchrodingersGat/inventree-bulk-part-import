"""Work out what an import would do, without saving anything.

The same code is intended to run again at the start of the import itself,
so nothing which is returned to the browser needs to be trusted later.
"""

import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from common.settings import get_global_setting
from company.models import Company, ManufacturerPart, SupplierPart
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _
from part.models import Part, PartCategory

# Fields which an import may change on an existing part
UPDATE_FIELDS = ["description", "assembly"]

# Fields which describe the part itself, so rows for the same part must agree
PART_FIELDS = [
    "description",
    "assembly",
    "category",
    "units",
    "keywords",
    "link",
    "image",
]

# The name of each field on the Part model, where it is different
MODEL_FIELDS = {"ipn": "IPN"}

TRUE_VALUES = {"true", "yes", "y", "1", "x"}
FALSE_VALUES = {"false", "no", "n", "0"}

MAX_SIMILAR_COMPANIES = 5


def make_key(*values: str) -> str:
    """Create a short key, so that decisions can be matched to a part or company."""
    return hashlib.sha256(json.dumps(values).encode()).hexdigest()[:16]


def parse_assembly(value: str) -> bool | None:
    """Interpret a yes / no column, or a 'type' column such as 'Sub-assembly'."""
    text = value.strip().casefold()

    if not text:
        return None

    if text in TRUE_VALUES or text in FALSE_VALUES:
        return text in TRUE_VALUES

    return "assembly" in text


def match_text(model, field_name: str, values: Iterable[str]):
    """Return records where a field matches any of the values, ignoring case."""
    values = set(values)

    # The exact values are also included, as SQLite only converts ASCII characters
    return model.objects.annotate(match_value=Lower(field_name)).filter(
        Q(match_value__in={value.lower() for value in values})
        | Q(**{f"{field_name}__in": values})
    )


def get_image_status(part: Part) -> str:
    """Determine if an image can be added to an existing part.

    Returns:
        'exists' if it already has an image, 'locked' if it is locked, or 'none'
    """
    if part.image:
        return "exists"

    if part.locked and get_global_setting("PART_ENABLE_LOCKING", create=False):
        return "locked"

    return "none"


def describe_part(part: Part) -> dict[str, Any]:
    """Return the details of an existing part, for display to the user."""
    return {
        "pk": part.pk,
        "IPN": part.IPN or "",
        "name": part.name,
        "revision": part.revision or "",
        "description": part.description,
        "active": part.active,
        "image_status": get_image_status(part),
    }


@dataclass
class PlannedPart:
    """A single part, which may be described by multiple rows."""

    key: str
    ipn: str
    name: str
    revision: str
    rows: list[dict] = field(default_factory=list)
    data: dict[str, Any] = field(default_factory=dict)

    # One of 'create', 'update', 'none' or 'skip' (or None if not yet decided)
    action: str | None = None
    part: Part | None = None
    candidates: list[Part] = field(default_factory=list)
    choices: list[str] = field(default_factory=list)

    values: dict[str, Any] = field(default_factory=dict)
    changes: list[dict] = field(default_factory=list)
    problems: list[dict] = field(default_factory=list)
    manufacturer_parts: list[dict] = field(default_factory=list)
    supplier_parts: list[dict] = field(default_factory=list)

    def add_problem(self, level: str, code: str, message, field_name=None):
        """Record a problem. The level is one of 'error', 'decision' or 'warning'."""
        self.problems.append({
            "level": level,
            "code": code,
            "message": str(message),
            "field": field_name,
        })

    @property
    def status(self) -> str:
        """Determine if this part is ready to import."""
        if self.action == "skip":
            return "skipped"

        levels = {problem["level"] for problem in self.problems}

        if "error" in levels:
            return "error"

        return "decision" if "decision" in levels else "ready"


class ImportPlanner:
    """Compare workbook rows with the existing records.

    Arguments:
        rows: List of {'line': int, 'data': {field: text}}
        can: Function which checks a permission, e.g. can(Part, 'add')
        category: The category for new parts, if the row does not provide one
        category_required: New parts cannot be imported without a category
        manufacturers: Include manufacturer data
        suppliers: Include supplier data
        part_decisions: Decisions made by the user, for each part key
        company_decisions: Decisions made by the user, for each company key
    """

    def __init__(
        self,
        rows: list[dict],
        can: Callable[[Any, str], bool],
        category: PartCategory | None = None,
        category_required: bool = True,
        manufacturers: bool = True,
        suppliers: bool = True,
        part_decisions: dict[str, dict] | None = None,
        company_decisions: dict[str, dict] | None = None,
    ):
        """Initialize the planner."""
        self.rows = rows
        self.can = can
        self.category = category
        self.category_required = category_required
        self.manufacturers = manufacturers
        self.suppliers = suppliers
        self.part_decisions = part_decisions or {}
        self.company_decisions = company_decisions or {}
        self.companies: dict[str, dict] = {}

    def build(self) -> dict[str, Any]:
        """Build the plan."""
        self.parts = self.group_rows()
        self.load_parts()
        self.load_categories()

        for item in self.parts:
            self.match_part(item)

        self.resolve_companies()
        self.load_company_parts()

        for item in self.parts:
            if item.action != "skip":
                self.plan_company_parts(item)
                self.plan_part(item)

        self.check_duplicates()

        for item in self.parts:
            self.check_permissions(item)

        return self.serialize()

    def group_rows(self) -> list[PlannedPart]:
        """Combine the rows which describe the same part."""
        groups: dict[str, PlannedPart] = {}

        for row in self.rows:
            data = row["data"]
            ipn, name, revision = (
                data.get(key, "") for key in ["ipn", "name", "revision"]
            )

            # Rows which do not identify a part cannot be combined
            identity = (
                [ipn, name, revision] if ipn or name else ["line", str(row["line"])]
            )
            key = make_key(*identity)

            if key not in groups:
                groups[key] = PlannedPart(key, ipn, name, revision)

            groups[key].rows.append(row)

        for item in groups.values():
            self.merge_rows(item)

        return list(groups.values())

    def merge_rows(self, item: PlannedPart) -> None:
        """Combine the values from each row. A blank value never replaces another."""
        item.data = {"ipn": item.ipn, "name": item.name, "revision": item.revision}

        for name in PART_FIELDS:
            values = []

            for row in item.rows:
                value = row["data"].get(name, "")

                if name == "assembly":
                    value = parse_assembly(value)

                if value not in ["", None] and value not in values:
                    values.append(value)

            item.data[name] = values[0] if values else None

            if len(values) > 1:
                item.add_problem(
                    "error",
                    "conflicting_values",
                    _("The rows for this part have different values"),
                    name,
                )

    def load_parts(self) -> None:
        """Load every existing part which could match."""
        self.parts_by_ipn = defaultdict(list)
        self.parts_by_name = defaultdict(list)

        ipns = {item.ipn for item in self.parts if item.ipn}
        names = {item.name for item in self.parts if item.name}

        for part in match_text(Part, "IPN", ipns):
            self.parts_by_ipn[part.IPN.casefold()].append(part)

        for part in match_text(Part, "name", names):
            self.parts_by_name[part.name.casefold()].append(part)

    def load_categories(self) -> None:
        """Load the categories which are named by the rows."""
        self.categories = defaultdict(list)

        names = {
            name
            for item in self.parts
            if item.data["category"]
            for name in [
                item.data["category"],
                self.normalize_path(item.data["category"]),
            ]
        }

        for category in match_text(PartCategory, "pathstring", names):
            self.categories[category.pathstring.casefold()].append(category)

        # A category can also be given by its name alone
        by_name = defaultdict(list)

        for category in match_text(PartCategory, "name", names):
            by_name[category.name.casefold()].append(category)

        for name, categories in by_name.items():
            self.categories.setdefault(name, categories)

    @staticmethod
    def normalize_path(value: str) -> str:
        """Remove spaces around each separator in a category path."""
        return re.sub(r"\s*/\s*", "/", value.strip())

    def match_part(self, item: PlannedPart) -> None:
        """Find the existing part, or ask the user if it is not certain."""
        decision = self.part_decisions.get(item.key, {})

        if decision.get("action") == "skip":
            item.action = "skip"
            return

        if not item.ipn and not item.name:
            item.add_problem(
                "error", "no_identifier", _("Enter a name or an IPN"), "name"
            )
            return

        match, question = self.find_candidates(item)

        if not question:
            item.part = match
            item.action = "update" if match else "create"
            item.choices = ["skip"]
            return

        # An identical part cannot be created again
        identical = any(
            (part.IPN or "", part.name, part.revision or "")
            == (item.ipn, item.name, item.revision)
            for part in item.candidates
        )

        item.choices = ["update", "skip"] if identical else ["update", "create", "skip"]
        chosen = {part.pk: part for part in item.candidates}.get(decision.get("part"))

        if decision.get("action") == "update" and chosen:
            item.action = "update"
            item.part = chosen
        elif decision.get("action") == "create" and "create" in item.choices:
            item.action = "create"
        else:
            # Either no decision has been made, or it no longer applies
            item.add_problem("decision", *question)

    def find_candidates(self, item: PlannedPart) -> tuple[Part | None, tuple | None]:
        """Find the existing parts which may be the same as this part.

        Returns:
            A tuple of (matching part, question for the user).
            If there is a question, the options are stored as candidates.
        """
        revision = item.revision
        by_name = self.parts_by_name[item.name.casefold()] if item.name else []

        if item.ipn:
            pool = self.parts_by_ipn[item.ipn.casefold()]
            exact = [part for part in pool if part.IPN == item.ipn]
        else:
            pool = by_name
            exact = [part for part in pool if part.name == item.name]

        exact = [part for part in exact if (part.revision or "") == revision]

        # If multiple parts share an IPN, the name may identify one of them
        if item.ipn and len(exact) > 1:
            exact = [part for part in exact if part.name == item.name] or exact

        if len(exact) > 1:
            item.candidates = exact
            return None, (
                "multiple_matches",
                _("More than one existing part matches. Which one is it?"),
            )

        if exact:
            match = exact[0]
            item.candidates = [match]

            if item.ipn and item.name and match.name != item.name:
                others = [
                    part
                    for part in by_name
                    if part.name == item.name
                    and (part.revision or "") == revision
                    and part.pk != match.pk
                ]

                if others:
                    item.candidates = [match, *others]
                    return None, (
                        "ipn_name_conflict",
                        _("The IPN and the name belong to different parts"),
                    )

            if not match.active:
                return None, (
                    "inactive_part",
                    _("The existing part is inactive. Should it be updated?"),
                )

            return match, None

        # There is no exact match, so look for parts which may be the same
        folded = revision.casefold()
        same_text = [p for p in pool if (p.revision or "").casefold() == folded]

        if same_text:
            item.candidates = same_text
            return None, (
                "case_mismatch",
                _("An existing part differs only by upper or lower case"),
            )

        no_ipn = [
            part
            for part in (by_name if item.ipn else [])
            if not part.IPN and (part.revision or "").casefold() == folded
        ]

        if no_ipn:
            item.candidates = no_ipn
            return None, (
                "ipn_missing",
                _(
                    "An existing part has the same name, but no IPN. Is it the same part?"
                ),
            )

        unclear = [part for part in pool if bool(part.revision) != bool(revision)]

        if unclear:
            item.candidates = unclear
            message = (
                _("The existing part has no revision. Is it the same part?")
                if revision
                else _("The existing part has a revision. Is it the same part?")
            )
            return None, ("revision_mismatch", message)

        return None, None

    def get_company_rows(self, item: PlannedPart):
        """Return the usable manufacturer and supplier data for each row."""
        for row in item.rows:
            data = row["data"]
            result = {"line": row["line"]}

            if self.manufacturers and data.get("manufacturer") and data.get("mpn"):
                result["manufacturer"] = (data["manufacturer"], data["mpn"])

            if self.suppliers and data.get("supplier") and data.get("sku"):
                result["supplier"] = (data["supplier"], data["sku"])

            yield result

    def resolve_companies(self) -> None:
        """Match each company by name. New companies must be confirmed by the user."""
        for item in self.parts:
            if item.action == "skip":
                continue

            for row in self.get_company_rows(item):
                for role in ["manufacturer", "supplier"]:
                    if role not in row:
                        continue

                    name = row[role][0]
                    key = make_key("company", name.casefold())
                    entry = self.companies.setdefault(
                        key,
                        {
                            "key": key,
                            "name": name,
                            "roles": [],
                            "lines": [],
                            "action": None,
                            "status": "ready",
                            "company": None,
                            "matches": [],
                            "new_roles": [],
                            "can_create": False,
                            "can_select": False,
                            "message": "",
                        },
                    )

                    if role not in entry["roles"]:
                        entry["roles"].append(role)

                    if row["line"] not in entry["lines"]:
                        entry["lines"].append(row["line"])

        if not self.companies:
            return

        if not self.can(Company, "view"):
            for entry in self.companies.values():
                entry["status"] = "error"
                entry["message"] = str(
                    _("You do not have permission to view companies")
                )
            return

        existing = defaultdict(list)

        for company in match_text(
            Company, "name", [entry["name"] for entry in self.companies.values()]
        ):
            existing[company.name.strip().casefold()].append(company)

        # Companies which were selected by the user
        selected = Company.objects.in_bulk([
            decision["company"]
            for decision in self.company_decisions.values()
            if decision.get("company")
        ])

        self.company_names: list[tuple[int, str]] | None = None

        for entry in self.companies.values():
            self.resolve_company(entry, existing[entry["name"].casefold()], selected)

    def resolve_company(self, entry: dict, matches: list, selected: dict) -> None:
        """Decide how a single company name is imported."""
        entry["can_select"] = True

        decision = self.company_decisions.get(entry["key"], {})
        action = decision.get("action")
        company = None

        if action == "skip":
            entry["action"] = "skip"
            entry["status"] = "skipped"
            return

        if action == "use":
            company = selected.get(decision.get("company"))

        if not company and len(matches) == 1:
            company = matches[0]

        if company:
            entry["action"] = "use"
            entry["company"] = {"pk": company.pk, "name": company.name}
            entry["new_roles"] = [
                role for role in entry["roles"] if not getattr(company, f"is_{role}")
            ]

            if entry["new_roles"] and not self.can(Company, "change"):
                entry["status"] = "error"
                entry["message"] = str(
                    _("You do not have permission to edit companies")
                )

            return

        if matches:
            entry["matches"] = [{"pk": c.pk, "name": c.name} for c in matches]
            entry["status"] = "decision"
            entry["message"] = str(
                _("More than one existing company has this name. Select one.")
            )
            return

        entry["can_create"] = True
        entry["matches"] = self.find_similar_companies(entry["name"])

        max_length = Company._meta.get_field("name").max_length

        if len(entry["name"]) > max_length:
            entry["status"] = "error"
            entry["message"] = str(
                _("The name is longer than %(limit)s characters")
                % {"limit": max_length}
            )
        elif action == "create":
            entry["action"] = "create"

            # The company may also have other roles, for parts which are not included
            for role in decision.get("roles", []):
                if role not in entry["roles"]:
                    entry["roles"].append(role)

            entry["new_roles"] = list(entry["roles"])

            if not self.can(Company, "add"):
                entry["status"] = "error"
                entry["message"] = str(_("You do not have permission to add companies"))
        else:
            entry["status"] = "decision"
            entry["message"] = str(
                _(
                    "This company does not exist. Create it, select an existing company, or leave it out."
                )
            )

    def find_similar_companies(self, name: str) -> list[dict]:
        """Find existing companies where one name contains the other.

        This catches the common mistakes, e.g. 'Digikey' and 'Digi-Key Electronics'.
        """

        def simplify(text: str) -> str:
            return "".join(re.findall(r"\w", text.casefold()))

        if self.company_names is None:
            self.company_names = [
                (pk, text, simplify(text))
                for pk, text in Company.objects.order_by("name").values_list(
                    "pk", "name"
                )
            ]

        target = simplify(name)

        # Very short names are found within many others
        return [
            {"pk": pk, "name": text}
            for pk, text, simple in self.company_names
            if min(len(simple), len(target)) >= 3
            and (simple in target or target in simple)
        ][:MAX_SIMILAR_COMPANIES]

    def load_company_parts(self) -> None:
        """Load the manufacturer and supplier parts for each existing part."""
        parts = [item.part.pk for item in self.parts if item.part]

        self.existing_mpns = {}
        self.existing_skus = {}

        # The oldest record is used if there are multiple matches
        for mp in ManufacturerPart.objects.filter(part__in=parts).order_by("-pk"):
            key = (mp.part_id, mp.manufacturer_id, (mp.MPN or "").casefold())
            self.existing_mpns[key] = mp

        for sp in SupplierPart.objects.filter(part__in=parts).order_by("-pk"):
            key = (sp.part_id, sp.supplier_id, sp.SKU.casefold())
            self.existing_skus[key] = sp

    def check_incomplete(self, item: PlannedPart) -> None:
        """Warn if a company or part number is provided without the other."""
        for enabled, company, number, message in [
            (
                self.manufacturers,
                "manufacturer",
                "mpn",
                _("Manufacturer data needs both a manufacturer and a part number"),
            ),
            (
                self.suppliers,
                "supplier",
                "sku",
                _("Supplier data needs both a supplier and a part number"),
            ),
        ]:
            if enabled and any(
                bool(row["data"].get(company)) != bool(row["data"].get(number))
                for row in item.rows
            ):
                item.add_problem("warning", "incomplete_company_data", message, company)

    def get_company(self, item: PlannedPart, name: str) -> dict | None:
        """Return the company, or None if it is left out of the import."""
        entry = self.companies[make_key("company", name.casefold())]

        if entry["status"] == "skipped":
            return None

        if entry["status"] != "ready":
            code = f"company_{entry['key']}"

            if all(problem["code"] != code for problem in item.problems):
                item.add_problem(
                    entry["status"],
                    code,
                    _("Company '%(name)s' must be resolved first") % {"name": name},
                )

        return entry

    def plan_company_parts(self, item: PlannedPart) -> None:
        """Plan the manufacturer and supplier parts for a single part."""
        self.check_incomplete(item)

        part_id = item.part.pk if item.part else None
        mpns: dict[tuple, dict] = {}
        skus: dict[tuple, dict] = {}

        def identify(entry: dict, number: str) -> tuple:
            """Two names may refer to the same company."""
            company = entry["company"]
            return (company["pk"] if company else entry["key"], number.casefold())

        def check_length(model, field_name: str, value: str, key: str):
            limit = model._meta.get_field(field_name).max_length
            if len(value) > limit:
                item.add_problem(
                    "error",
                    "too_long",
                    _("The value is longer than %(limit)s characters")
                    % {"limit": limit},
                    key,
                )

        for row in self.get_company_rows(item):
            manufacturer_part = None

            if "manufacturer" in row:
                name, mpn = row["manufacturer"]

                if entry := self.get_company(item, name):
                    key = identify(entry, mpn)

                    if key not in mpns:
                        check_length(ManufacturerPart, "MPN", mpn, "mpn")
                        existing = self.existing_mpns.get((part_id, *key))
                        mpns[key] = {
                            "company": entry["key"],
                            "manufacturer": name,
                            "MPN": mpn,
                            "pk": existing.pk if existing else None,
                            "action": "none" if existing else "create",
                        }

                    manufacturer_part = mpns[key]

            if "supplier" in row:
                name, sku = row["supplier"]
                entry = self.get_company(item, name)

                if not entry:
                    continue

                key = identify(entry, sku)

                if key in skus:
                    continue

                check_length(SupplierPart, "SKU", sku, "sku")
                existing = self.existing_skus.get((part_id, *key))
                action = "none" if existing else "create"

                if existing and manufacturer_part:
                    if not existing.manufacturer_part_id:
                        action = "link"
                    elif existing.manufacturer_part_id != manufacturer_part["pk"]:
                        item.add_problem(
                            "warning",
                            "different_link",
                            _(
                                "Supplier part '%(sku)s' is linked to a different "
                                "manufacturer part, which will not be changed"
                            )
                            % {"sku": sku},
                        )

                skus[key] = {
                    "company": entry["key"],
                    "supplier": name,
                    "SKU": sku,
                    "MPN": manufacturer_part["MPN"] if manufacturer_part else "",
                    "manufacturer": manufacturer_part["company"]
                    if manufacturer_part
                    else None,
                    "pk": existing.pk if existing else None,
                    "action": action,
                }

        item.manufacturer_parts = list(mpns.values())
        item.supplier_parts = list(skus.values())

    def plan_part(self, item: PlannedPart) -> None:
        """Plan the changes to the part itself."""
        if item.action == "create":
            self.plan_create(item)
        elif item.action == "update" and item.part:
            self.plan_update(item, item.part)

    def plan_create(self, item: PlannedPart) -> None:
        """Plan a new part, and check that it is valid."""
        data = item.data

        item.values = {
            "name": item.name,
            "IPN": item.ipn,
            "revision": item.revision,
            "description": data["description"] or "",
            "units": data["units"] or "",
            "keywords": data["keywords"] or "",
            "link": data["link"] or "",
            "component": True,
        }

        # If these are not provided, InvenTree uses its own default values
        if data["assembly"] is not None:
            item.values["assembly"] = data["assembly"]

        if item.manufacturer_parts or item.supplier_parts:
            item.values["purchaseable"] = True

        if not item.name:
            item.add_problem(
                "error", "name_required", _("A new part must have a name"), "name"
            )
        else:
            self.validate_part(item, Part(**item.values))

        if not item.values["description"]:
            item.add_problem(
                "warning",
                "no_description",
                _("The part has no description"),
                "description",
            )

        category = self.find_category(item)
        item.values["category"] = category.pk if category else None

        if category:
            item.data["category"] = category.pathstring

    def validate_part(self, item: PlannedPart, part: Part) -> None:
        """Run the validation checks which do not require the part to be saved."""
        errors: dict[str, list] = {}

        for check in [part.clean_fields, part.clean]:
            try:
                check()
            except ValidationError as exc:
                found = (
                    exc.message_dict
                    if hasattr(exc, "error_dict")
                    else {"": exc.messages}
                )
                for name, messages in found.items():
                    errors.setdefault(name, messages)

        for name, messages in errors.items():
            item.add_problem(
                "error", "invalid_value", " ".join(messages), name.lower() or None
            )

    def find_category(self, item: PlannedPart) -> PartCategory | None:
        """Find the category for a new part.

        If the row has a category which cannot be used, the user must correct it.
        """
        name = item.data["category"]

        if not name:
            if self.category_required and not self.category:
                item.add_problem(
                    "error",
                    "category_required",
                    _("A new part must have a category"),
                    "category",
                )

            return self.category

        matches = self.categories.get(name.casefold()) or self.categories.get(
            self.normalize_path(name).casefold(), []
        )

        if len(matches) == 1 and not matches[0].structural:
            return matches[0]

        if not matches:
            message = _("Category '%(name)s' does not exist")
        elif len(matches) > 1:
            message = _(
                "More than one category is named '%(name)s'. Enter the full path."
            )
        else:
            message = _("Category '%(name)s' is structural, so cannot contain parts")

        item.add_problem(
            "error", "invalid_category", message % {"name": name}, "category"
        )

        return None

    def plan_update(self, item: PlannedPart, part: Part) -> None:
        """Plan the changes to an existing part. A blank value is never applied."""
        for name in UPDATE_FIELDS:
            new = item.data[name]
            old = getattr(part, name)

            if new not in [None, ""] and new != old:
                item.changes.append({"field": name, "old": old, "new": new})

        # The user has confirmed that this is the same part
        if item.revision and not part.revision:
            item.changes.append({
                "field": "revision",
                "old": "",
                "new": item.revision,
            })

        if (
            item.changes
            and part.locked
            and get_global_setting("PART_ENABLE_LOCKING", create=False)
        ):
            item.changes = []
            item.add_problem(
                "warning",
                "locked_part",
                _("The part is locked, so its details will not be changed"),
            )

        for change in item.changes:
            try:
                Part._meta.get_field(change["field"]).clean(change["new"], part)
            except ValidationError as exc:
                item.add_problem(
                    "error", "invalid_value", " ".join(exc.messages), change["field"]
                )

        for name in ["name", "ipn"]:
            new = getattr(item, name)
            old = getattr(part, MODEL_FIELDS.get(name, name)) or ""

            if new and new != old:
                item.add_problem(
                    "warning",
                    "not_updated",
                    _("The existing value '%(value)s' will not be changed")
                    % {"value": old},
                    name,
                )

        company_parts = item.manufacturer_parts + item.supplier_parts
        new_company_parts = [e for e in company_parts if e["action"] != "none"]

        if new_company_parts and not part.purchaseable:
            item.add_problem(
                "error",
                "not_purchaseable",
                _(
                    "The existing part is not marked as purchaseable, "
                    "so it cannot have manufacturer or supplier data"
                ),
            )

        if not item.changes and not new_company_parts:
            item.action = "none"

    def check_duplicates(self) -> None:
        """Check for parts which would conflict with each other."""
        targets = defaultdict(list)
        new_ipns = defaultdict(list)
        new_names = defaultdict(list)

        for item in self.parts:
            if item.action in ["update", "none"] and item.part:
                targets[item.part.pk].append(item)
            elif item.action == "create":
                if item.ipn:
                    new_ipns[item.ipn.casefold()].append(item)
                if item.name:
                    key = (item.name.casefold(), item.revision.casefold())
                    new_names[key].append(item)

        for items in targets.values():
            if len(items) > 1:
                for item in items:
                    item.add_problem(
                        "error",
                        "duplicate_target",
                        _("Other rows (%(lines)s) also match this part")
                        % {"lines": self.list_other_lines(item, items)},
                    )

        if not get_global_setting("PART_ALLOW_DUPLICATE_IPN", create=False):
            for ipn, items in new_ipns.items():
                for item in items:
                    if self.parts_by_ipn[ipn]:
                        item.add_problem(
                            "error",
                            "duplicate_ipn",
                            _("An existing part already uses this IPN"),
                            "ipn",
                        )
                    elif len(items) > 1:
                        item.add_problem(
                            "error",
                            "duplicate_ipn",
                            _("Other new parts (lines %(lines)s) use the same IPN")
                            % {"lines": self.list_other_lines(item, items)},
                            "ipn",
                        )

        for items in new_names.values():
            if len(items) > 1:
                for item in items:
                    item.add_problem(
                        "warning",
                        "repeated_name",
                        _("Other new parts (lines %(lines)s) have the same name")
                        % {"lines": self.list_other_lines(item, items)},
                        "name",
                    )

    @staticmethod
    def list_other_lines(item: PlannedPart, items: list[PlannedPart]) -> str:
        """List the lines which belong to the other parts."""
        lines = [
            row["line"] for other in items if other is not item for row in other.rows
        ]
        text = ", ".join(map(str, lines[:10]))
        return f"{text}..." if len(lines) > 10 else text

    def check_permissions(self, item: PlannedPart) -> None:
        """Check that the user is allowed to make the planned changes."""
        checks = [
            (item.action == "create", Part, "add", _("add parts")),
            (bool(item.changes), Part, "change", _("edit parts")),
        ]

        for entries, model, label in [
            (item.manufacturer_parts, ManufacturerPart, _("manufacturer parts")),
            (item.supplier_parts, SupplierPart, _("supplier parts")),
        ]:
            actions = {entry["action"] for entry in entries}
            checks += [
                (
                    "create" in actions,
                    model,
                    "add",
                    _("add %(type)s") % {"type": label},
                ),
                (
                    "link" in actions,
                    model,
                    "change",
                    _("edit %(type)s") % {"type": label},
                ),
            ]

        for required, model, permission, label in checks:
            if required and not self.can(model, permission):
                item.add_problem(
                    "error",
                    "permission",
                    _("You do not have permission to %(action)s") % {"action": label},
                )

    def get_fingerprint(self, item: PlannedPart) -> str:
        """Summarize everything which the user is asked to approve.

        This is compared at the time of import, in case the database has changed.
        Each company is identified by name, as a new company is created by the first
        part which uses it, and already exists when the others are imported.
        """
        company_parts = item.manufacturer_parts + item.supplier_parts
        companies = {
            key: (self.companies[key]["company"] or self.companies[key])["name"]
            for key in {entry["company"] for entry in company_parts}
        }
        companies = {key: name.strip().casefold() for key, name in companies.items()}

        content = [
            item.action,
            item.part.pk if item.part else None,
            item.values,
            item.changes,
            item.manufacturer_parts,
            item.supplier_parts,
            companies,
        ]

        text = json.dumps(content, sort_keys=True, default=str)
        return hashlib.sha256(text.encode()).hexdigest()

    def serialize(self) -> dict[str, Any]:
        """Return the plan as plain data."""
        parts = [
            {
                "key": item.key,
                "lines": [row["line"] for row in item.rows],
                "status": item.status,
                "action": item.action,
                "data": item.data,
                "part": describe_part(item.part) if item.part else None,
                "candidates": [describe_part(part) for part in item.candidates],
                "choices": item.choices,
                "changes": item.changes,
                "manufacturer_parts": item.manufacturer_parts,
                "supplier_parts": item.supplier_parts,
                "problems": item.problems,
                "fingerprint": self.get_fingerprint(item),
            }
            for item in self.parts
        ]

        summary = dict.fromkeys(
            ["create", "update", "none", "decision", "error", "skipped"], 0
        )

        for part in parts:
            ready = part["status"] == "ready"
            summary[part["action"] if ready else part["status"]] += 1

        return {
            "parts": parts,
            "companies": list(self.companies.values()),
            "summary": summary,
            "category_required": self.category_required,
        }
