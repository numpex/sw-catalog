#!/usr/bin/env python3
import argparse
import json
import os
import subprocess
import sys
import time
from urllib.request import urlopen, Request
from urllib.error import URLError, HTTPError

try:
    from jsonschema import validate, ValidationError
except ImportError:
    validate = None


# ------------------------------------------------------------
# Logging
# ------------------------------------------------------------
def log(level, msg):
    print(f"[{level.upper():7}] {msg}")


# ------------------------------------------------------------
# Repo root detection: walk upward until a .git file or folder
# ------------------------------------------------------------
def find_repo_root(start_dir):
    current = os.path.abspath(start_dir)
    while True:
        if os.path.exists(os.path.join(current, ".git")):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            return None  # filesystem root reached
        current = parent


# ------------------------------------------------------------
# Robust fetch: in-memory cache + retries for remote URLs
# ------------------------------------------------------------
_FETCH_CACHE = {}

def fetch_with_retry(url, retries=4, backoff=1.7, timeout=10):
    """Fetch remote JSON with retry logic and caching."""
    # Return cached value
    if url in _FETCH_CACHE:
        return _FETCH_CACHE[url]

    last_exc = None
    for attempt in range(retries):
        try:
            req = Request(url, headers={"User-Agent": "projectmeta-fetcher"})
            with urlopen(req, timeout=timeout) as resp:
                data = resp.read().decode()
            # Validate JSON
            json.loads(data)
            _FETCH_CACHE[url] = data
            return data
        except Exception as e:
            last_exc = e
            wait = backoff ** attempt
            log("warn", f"Fetch failed for {url}: {e}; retrying in {wait:.1f}s...")
            time.sleep(wait)

    log("error", f"Permanent failure fetching {url}: {last_exc}")
    return None

# ------------------------------------------------------------
# Fetch JSON from remote or local file
# ------------------------------------------------------------
def fetch(source: str, repo_root: str, strict=False):
    """
    Retrieve JSON from:
      - HTTP(S) URL   → via GET
      - local:...     → repo-local JSON file
    """
    # ---- LOCAL MODE -----------------------------------------------------
    if source.startswith("local:"):
        rel_path = source[len("local:"):]
        local_path = os.path.normpath(os.path.join(repo_root, rel_path))

        # Security check: stay inside repo
        if not local_path.startswith(repo_root):
            log("error", f"Forbidden local path outside repo: {rel_path}")
            if strict:
                sys.exit(1)
            return None

        if not os.path.isfile(local_path):
            log("warn", f"Local source not found: {local_path}")
            if strict:
                sys.exit(1)
            return None

        try:
            with open(local_path, "r") as f:
                data = f.read()
            json.loads(data)  # validation
            return data
        except Exception as e:
            log("warn", f"Failed to read local file {local_path}: {e}")
            if strict:
                sys.exit(1)
            return None

    # ---- REMOTE MODE -----------------------------------------------------
    try:
        log("info", f"Fetching {source}")
        return fetch_with_retry(source)
    except (HTTPError, URLError) as e:
        log("warn", f"Failed to fetch {source}: {e}")
    except json.JSONDecodeError:
        log("warn", f"Invalid JSON at {source}")
    except Exception as e:
        log("warn", f"Unexpected error while fetching {source}: {e}")

    if strict:
        sys.exit(1)
    return None


# ------------------------------------------------------------
# jq utilities
# ------------------------------------------------------------
def run_jq(expr, json_data):
    """Run jq expression and preserve the JSON type of its result."""
    try:
        proc = subprocess.run(
            ["jq", "-ce", expr],
            input=json_data.encode(),
            capture_output=True,
            check=False
        )
        stdout = proc.stdout.decode().strip()
        # jq -e returns exit code 1 when the result is null.
        if proc.returncode == 1 and stdout == "null":
            return None
        if proc.returncode == 0:
            value = json.loads(stdout)
            if value is not None and value != "":
                return value
        else:
            msg = proc.stderr.decode().strip() or stdout
            log("warn", f"jq {expr} failed: {msg}")
    except FileNotFoundError:
        log("error", "jq not found. Please install jq or use pyjq.")
        sys.exit(1)
    except Exception as e:
        log("warn", f"jq exception: {e}")
    return None


def extract_fields(json_data, fields, fail_on_missing=False):
    """Extract fields using jq expressions."""
    result = {}
    for target, jq_expr in fields.items():
        if jq_expr in (None, "null", ""):
            continue
        val = run_jq(jq_expr, json_data)
        if val is not None:
            result[target] = val
        elif fail_on_missing:
            log("error", f"Missing required field: {target}")
            sys.exit(1)
    return result


# ------------------------------------------------------------
# Project lookup and update logic
# ------------------------------------------------------------
def find_project(existing_projects, name):
    for proj in existing_projects:
        if proj.get("name") == name:
            return proj
    return None


def update_project(existing, updates):
    for k, v in updates.items():
        if k == "name":
            continue
        if k in existing:
            if existing[k] != v:
                log("info", f"Updating {k} for {existing['name']}: '{existing[k]}' → '{v}'")
                existing[k] = v
        else:
            log("info", f"Adding {k} to {existing['name']}: '{v}'")
            existing[k] = v


def load_mapping_fields(mapping_ref, strict=False):
    """Load external mapping definition."""
    log("info", f"Loading mappingRef from {mapping_ref}")
    if not (mapping_ref.startswith("http://") or mapping_ref.startswith("https://")):
        log("error", f"mappingRef must be an HTTP(S) URL, got: {mapping_ref}")
        if strict:
            sys.exit(1)
        return None

    data = fetch(mapping_ref, repo_root="", strict=strict)
    if not data:
        return None

    try:
        mapping = json.loads(data)
        return {k: v for k, v in mapping.items() if isinstance(v, str)}
    except json.JSONDecodeError as e:
        log("warn", f"Invalid JSON in mappingRef {mapping_ref}: {e}")
        if strict:
            sys.exit(1)
    return None


# ------------------------------------------------------------
# Process one mapping item (may produce multiple projects)
# ------------------------------------------------------------
def process_project_mapping(proj_cfg, existing_projects, args, repo_root):
    source = proj_cfg.get("source")
    fields = proj_cfg.get("fields", {})
    mapping_ref = proj_cfg.get("mappingRef")
    allow = proj_cfg.get("allow", "update")  # default = update

    if not source:
        log("warn", f"Skipping mapping entry without source: {proj_cfg}")
        return

    # fields / mappingRef handling
    if mapping_ref and fields:
        log("warn", f"Mapping defines both 'mappingRef' and 'fields'; using 'fields'.")
    elif mapping_ref:
        fields = load_mapping_fields(mapping_ref, strict=args.strict)
        if not fields:
            log("warn", f"Could not load mappingRef for {source}; skipping.")
            return
    elif not fields:
        log("warn", f"Mapping for source {source} has neither 'fields' nor 'mappingRef'; skipping.")
        return

    json_data = fetch(source, repo_root, strict=args.strict)
    if not json_data:
        return

    try:
        parsed = json.loads(json_data)
    except json.JSONDecodeError as e:
        log("error", f"Invalid JSON from source {source}: {e}")
        if args.strict:
            sys.exit(1)
        return

    # Always treat as list
    items = parsed if isinstance(parsed, list) else [parsed]

    for idx, item in enumerate(items):
        extracted = extract_fields(json.dumps(item), fields, fail_on_missing=args.fail_on_missing)
        if not extracted:
            continue

        # Optional name
        name = proj_cfg.get("name") or extracted.get("name")
        if not name:
            log("error", f"No 'name' for item #{idx} in source {source}")
            if args.strict:
                sys.exit(1)
            continue

        existing_entry = find_project(existing_projects, name)
        exists = existing_entry is not None

        # Allow policy
        if exists and allow not in ("both", "update"):
            log("error", f"Project '{name}' exists but allow={allow} forbids update.")
            if args.strict:
                sys.exit(1)
            continue
        if not exists and allow not in ("both", "create"):
            log("error", f"Project '{name}' does not exist but allow={allow} forbids creation.")
            if args.strict:
                sys.exit(1)
            continue

        # Update or create
        if exists:
            log("info", f"Updating project {name}")
            update_project(existing_entry, extracted)
        else:
            log("info", f"Adding new project {name}")
            if "name" in extracted:
                extracted.pop("name")
            new_entry = {"name": name, **extracted}
            existing_projects.append(new_entry)


# ------------------------------------------------------------
# NumPEx contributions reference and normalization
# ------------------------------------------------------------
def load_contributions_reference(path):
    """Load and validate the canonical NumPEx projects reference."""
    try:
        with open(path) as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        log("error", f"Could not load contributions reference '{path}': {e}")
        sys.exit(1)

    if not isinstance(data, dict) or not isinstance(data.get("projects"), list):
        log("error", "Contributions reference must be an object with a 'projects' array.")
        sys.exit(1)

    identifiers = {}
    projects = {}

    def register_identifier(identifier, canonical, kind):
        if not isinstance(identifier, str) or not identifier.strip():
            raise ValueError(f"{kind} identifier must be a non-empty string")
        key = identifier.strip().lower()
        if key in identifiers:
            raise ValueError(
                f"Identifier '{identifier}' conflicts with '{identifiers[key]}'"
            )
        identifiers[key] = canonical

    try:
        for index, entry in enumerate(data["projects"]):
            if not isinstance(entry, dict):
                raise ValueError(f"projects[{index}] must be an object")

            canonical = entry.get("canonical")
            if not isinstance(canonical, str) or not canonical.strip():
                raise ValueError(f"projects[{index}].canonical must be a non-empty string")
            canonical = canonical.strip()
            if canonical != canonical.lower():
                raise ValueError(
                    f"Canonical identifier '{canonical}' must be lowercase"
                )

            workpackages = entry.get("workpackages")
            if workpackages is not None:
                if not isinstance(workpackages, list):
                    raise ValueError(
                        f"workpackages for '{canonical}' must be an array"
                    )
                if any(type(wp) is not int or wp < 0 for wp in workpackages):
                    raise ValueError(
                        f"workpackages for '{canonical}' must contain non-negative integers"
                    )
                if len(workpackages) != len(set(workpackages)):
                    raise ValueError(
                        f"workpackages for '{canonical}' contains duplicates"
                    )

            projects[canonical] = set(workpackages) if workpackages is not None else None
            register_identifier(canonical, canonical, "Canonical")

            aliases = entry.get("aliases", [])
            if not isinstance(aliases, list):
                raise ValueError(f"aliases for '{canonical}' must be an array")
            for alias in aliases:
                register_identifier(alias, canonical, "Alias")

    except ValueError as e:
        log("error", f"Invalid contributions reference: {e}")
        sys.exit(1)

    log("info", f"Loaded {len(projects)} NumPEx projects from {path}.")
    return identifiers, projects


def normalize_and_validate_contributions(projects, reference):
    """Resolve contribution aliases and validate their workpackages."""
    identifiers, reference_projects = reference

    for software in projects:
        if "contributions" not in software:
            continue

        name = software.get("name", "<unnamed>")
        contributions = software["contributions"]
        if not isinstance(contributions, list):
            log("error", f"Contributions for '{name}' must be an array.")
            sys.exit(1)

        seen_projects = set()
        for index, contribution in enumerate(contributions):
            prefix = f"Contribution #{index + 1} for '{name}'"
            if not isinstance(contribution, dict):
                log("error", f"{prefix} must be an object.")
                sys.exit(1)

            project = contribution.get("project")
            if not isinstance(project, str) or not project.strip():
                log("error", f"{prefix} requires a non-empty 'project' string.")
                sys.exit(1)

            supplied_id = project.strip().lower()
            canonical = identifiers.get(supplied_id)
            if canonical is None:
                log("error", f"{prefix}: unknown NumPEx project '{project}'.")
                sys.exit(1)

            if canonical in seen_projects:
                log(
                    "error",
                    f"{prefix}: project '{canonical}' is contributed more than once "
                    "(possibly through aliases)."
                )
                sys.exit(1)
            seen_projects.add(canonical)
            contribution["project"] = canonical

            if "workpackages" in contribution:
                workpackages = contribution["workpackages"]
                if not isinstance(workpackages, list) or any(
                    type(wp) is not int or wp < 0 for wp in workpackages
                ):
                    log(
                        "error",
                        f"{prefix}: 'workpackages' must be an array of non-negative integers."
                    )
                    sys.exit(1)
                if len(workpackages) != len(set(workpackages)):
                    log("error", f"{prefix}: duplicate workpackage numbers.")
                    sys.exit(1)

                allowed = reference_projects[canonical]
                if allowed is not None:
                    invalid = sorted(set(workpackages) - allowed)
                    if invalid:
                        log(
                            "error",
                            f"{prefix}: workpackages {invalid} are not defined for "
                            f"NumPEx project '{canonical}'."
                        )
                        sys.exit(1)


# ------------------------------------------------------------
# Some utitility functions for  URL validation
# ------------------------------------------------------------

# ------------------------------------------------------------
# URL validation
# ------------------------------------------------------------
def check_url(url, retries=3, backoff=1.7, timeout=10):
    """
    Check whether a URL appears to be broken.

    Returns:
        ("ok", None)       if the URL is reachable
        ("broken", reason) if the URL clearly does not exist
        ("unknown", reason) if the URL cannot be reliably checked
    """
    last_error = None

    for attempt in range(retries):
        try:
            req = Request(
                url,
                headers={"User-Agent": "projectmeta-url-checker"},
            )

            with urlopen(req, timeout=timeout) as resp:
                if 200 <= resp.status < 400:
                    return "ok", None

                return "unknown", f"HTTP {resp.status}"

        except HTTPError as e:
            # Strong evidence that the resource no longer exists.
            if e.code in (404, 410):
                return "broken", f"HTTP {e.code} {e.reason}"

            # Do not classify anti-bot, authentication, rate limiting,
            # or server errors as broken.
            last_error = f"HTTP {e.code} {e.reason}"

        except URLError as e:
            last_error = str(e.reason)

        except TimeoutError:
            last_error = "timeout"

        except Exception as e:
            last_error = str(e)

        if attempt < retries - 1:
            wait = backoff ** attempt
            log(
                "warn",
                f"URL check failed for {url}: {last_error}; "
                f"retrying in {wait:.1f}s..."
            )
            time.sleep(wait)

    # Network/server problems are not necessarily evidence of a
    # broken URL, so leave them as unknown.
    return "unknown", last_error


def check_project_urls(projects_data, schema):
    """
    Check all URL fields defined as uriOrArray in the schema.

    Returns:
        A list of:
            (project_name, field, url, status, reason)
    """
    project_schema = (
        schema
        .get("properties", {})
        .get("projects", {})
        .get("items", {})
    )

    url_fields = [
        name
        for name, definition
        in project_schema.get("properties", {}).items()
        if definition.get("$ref") == "#/$defs/uriOrArray"
    ]

    results = []

    for project in projects_data.get("projects", []):
        project_name = project.get("name", "<unnamed>")

        for field in url_fields:
            value = project.get(field)

            if value is None:
                continue

            # uriOrArray allows either a single URL or an array.
            urls = value if isinstance(value, list) else [value]

            for url in urls:
                log(
                    "info",
                    f"Checking URL for project '{project_name}', "
                    f"field '{field}': {url}"
                )

                status, reason = check_url(url)

                results.append(
                    (project_name, field, url, status, reason)
                )

    return results
# ------------------------------------------------------------
# Main
# ------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(
        description="Update an existing projects.json from external sources using a mapping file."
    )
    parser.add_argument("mapping", help="Path to mapping JSON file")
    parser.add_argument("projects", help="Path to existing projects.json file")
    parser.add_argument(
        "contributions_ref",
        help="Path to the valid-contributions.json NumPEx reference file"
    )
    parser.add_argument("--schema", help="Optional validation schema")
    parser.add_argument("--strict", action="store_true", help="Exit on fetch/JSON errors")
    parser.add_argument("--fail-on-missing", action="store_true", help="Fail if jq field is missing")
    parser.add_argument("--inplace", action="store_true", help="Overwrite the projects.json file")
    parser.add_argument("-o", "--output", help="Output file instead of overwriting")
    parser.add_argument("--sort", action="store_true", help="Sort projects by their 'name' before output")
    args = parser.parse_args()

    # Load mapping
    try:
        with open(args.mapping) as f:
            mapping = json.load(f)
    except json.JSONDecodeError as e:
        log("error", f"Invalid mapping JSON: {e}")
        sys.exit(1)

    # Detect repo root
    repo_root = find_repo_root(os.path.dirname(os.path.abspath(args.mapping)))
    if not repo_root:
        repo_root = os.path.dirname(os.path.abspath(args.mapping))
    log("info", f"Repo root: {repo_root}")

    # Load existing projects
    try:
        with open(args.projects) as f:
            projects_data = json.load(f)
    except json.JSONDecodeError as e:
        log("error", f"Invalid projects JSON: {e}")
        sys.exit(1)

    existing_projects = projects_data.get("projects", [])
    projects_cfg = mapping.get("projects", [])

    # Load the mandatory NumPEx contributions reference
    contributions_reference = load_contributions_reference(args.contributions_ref)

    # Apply updates
    for proj_cfg in projects_cfg:
        process_project_mapping(proj_cfg, existing_projects, args, repo_root)

    # Normalize and validate NumPEx contributions before schema validation
    normalize_and_validate_contributions(existing_projects, contributions_reference)

    # Schema validation
    if args.schema:
        if not validate:
            log("warn", "jsonschema not installed")
        else:
            with open(args.schema) as f:
                schema = json.load(f)
            try:
                validate(instance=projects_data, schema=schema)
                log("info", "Schema validation OK.")
            except ValidationError as e:
                log("error", f"Schema validation failed: {e.message}")
                if args.strict:
                    sys.exit(1)

    # Check URL fields are not broken
    if args.schema and validate and schema:
        url_results = check_project_urls(projects_data, schema)

        broken = [
            result
            for result in url_results
            if result[3] == "broken"
        ]

        unknown = [
            result
            for result in url_results
            if result[3] == "unknown"
        ]

        for project_name, field, url, status, reason in broken:
            log(
                "error",
                f"Broken URL for project '{project_name}', "
                f"field '{field}': {url} ({reason})"
            )

        for project_name, field, url, status, reason in unknown:
            log(
                "warn",
                f"Could not verify URL for project '{project_name}', "
                f"field '{field}': {url} ({reason})"
            )

        if broken and args.strict:
            sys.exit(1)
            
    # Sort projects by name if requested
    if args.sort:
        try:
            projects_data["projects"].sort(
                key=lambda p: (p.get("name") or "").casefold()
            )
            log("info", "Projects sorted by name.")
        except Exception as e:
            log("error", f"Failed to sort projects: {e}")
            sys.exit(1)
            
    # Generate output, either inplace or to a specified output file
    if args.output:
        output_path = args.output
    elif args.inplace:
        output_path = args.projects
    else:
        log("error", "No output generated. You must provide either --inplace or --output.")
        sys.exit(1)
        
    with open(output_path, "w") as f:
        json.dump(projects_data, f, indent=2)
        f.write("\n")

    log("info", f"Updated {output_path} with {len(existing_projects)} projects.")


if __name__ == "__main__":
    main()
