#!/usr/bin/env python3
"""
Phase 5.3+5.4: Apply RLS context to all route files.

This script:
1. Adds OrganizationContext + set_rls_context imports to route files
2. Adds org parameter to authenticated endpoints that access tenant data
3. Adds set_rls_context() call at the start of each endpoint
4. Removes legacy filter_campaigns_by_user() calls

Run with --dry-run to see what would change without modifying files.
"""
import re
import os
import sys

ROUTES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "app", "routes"
)

DRY_RUN = "--dry-run" in sys.argv
modified_count = 0


def save_file(filepath, content):
    global modified_count
    if not DRY_RUN:
        with open(filepath, 'w') as f:
            f.write(content)
    modified_count += 1


def add_imports(content):
    """Add OrganizationContext and set_rls_context imports if missing."""
    # Add OrganizationContext import
    if 'OrganizationContext' not in content:
        # Try to add to existing security import
        m = re.search(r'(from app\.core\.security import )([^\n]+)', content)
        if m:
            existing = m.group(2).rstrip()
            content = content.replace(
                m.group(0),
                f"{m.group(1)}{existing}, get_current_organization, OrganizationContext"
            )
        else:
            # Check for saas_security import and add after it
            m2 = re.search(r'(from app\.core\.saas_security import [^\n]+)', content)
            if m2:
                content = content.replace(
                    m2.group(0),
                    f"{m2.group(0)}\nfrom app.core.security import get_current_organization, OrganizationContext"
                )
            else:
                # Add before session import
                m3 = re.search(r'(from app\.db\.session import)', content)
                if m3:
                    content = content.replace(
                        m3.group(0),
                        f"from app.core.security import get_current_organization, OrganizationContext\n{m3.group(0)}"
                    )

    # Add set_rls_context import
    if 'set_rls_context' not in content:
        m = re.search(r'(from app\.db\.session import )([^\n]+)', content)
        if m:
            content = content.replace(
                m.group(0),
                f"{m.group(1)}{m.group(2).rstrip()}, set_rls_context"
            )

    return content


def find_endpoints(content):
    """Find all async endpoint functions and their signatures."""
    # Pattern: async def name(... with Depends(get_*_db) and Depends(get_current_user*)
    endpoints = []
    lines = content.split('\n')
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.strip().startswith('async def ') and '(' in line:
            # Collect full signature (may span multiple lines)
            sig_lines = [line]
            paren_depth = line.count('(') - line.count(')')
            j = i + 1
            while paren_depth > 0 and j < len(lines):
                sig_lines.append(lines[j])
                paren_depth += lines[j].count('(') - lines[j].count(')')
                j += 1

            full_sig = '\n'.join(sig_lines)

            # Check if this endpoint has a DB dependency and auth
            has_db = any(x in full_sig for x in [
                'get_marketing_db', 'get_app_db', 'get_db)'
            ])
            has_auth = any(x in full_sig for x in [
                'get_current_user', 'get_current_active_user',
                'get_current_clearpath_employee',
                'get_user_or_api_key'
            ])
            has_org = 'OrganizationContext' in full_sig or 'get_current_organization' in full_sig

            endpoints.append({
                'start_line': i,
                'end_line': j,  # line after last sig line
                'sig_lines': sig_lines,
                'full_sig': full_sig,
                'has_db': has_db,
                'has_auth': has_auth,
                'has_org': has_org,
            })
            i = j
        else:
            i += 1

    return endpoints


def add_org_to_endpoint(lines, endpoint):
    """Add org parameter and set_rls_context to an endpoint."""
    if endpoint['has_org']:
        return lines, False  # Already has org context

    if not endpoint['has_db'] or not endpoint['has_auth']:
        return lines, False  # No DB or no auth - skip

    # Find the DB variable name
    db_var = 'db'
    dm = re.search(r'(\w+):\s*Session\s*=\s*Depends\((?:get_marketing_db|get_app_db|get_db)\)', endpoint['full_sig'])
    if dm:
        db_var = dm.group(1)

    start = endpoint['start_line']
    end = endpoint['end_line']

    # Find where to insert org parameter (before closing paren or after first Depends)
    sig_lines = list(lines[start:end])

    # Find a Depends line to insert before
    inserted = False
    for k in range(1, len(sig_lines)):
        if 'Depends(' in sig_lines[k]:
            indent = re.match(r'(\s*)', sig_lines[k]).group(1)
            sig_lines.insert(k, f'{indent}org: OrganizationContext = Depends(get_current_organization),')
            inserted = True
            break

    if not inserted:
        # Insert before the closing paren line
        indent = '    '
        if len(sig_lines) > 1:
            indent = re.match(r'(\s*)', sig_lines[1]).group(1)
        sig_lines.insert(-1, f'{indent}org: OrganizationContext = Depends(get_current_organization),')

    # Replace the signature lines
    new_lines = lines[:start] + sig_lines + lines[end:]

    # Now find the body start and insert set_rls_context
    body_start = start + len(sig_lines)

    # Skip docstring if present
    if body_start < len(new_lines) and new_lines[body_start].strip().startswith('"""'):
        # Multi-line docstring
        if new_lines[body_start].strip().endswith('"""') and new_lines[body_start].strip() != '"""':
            body_start += 1  # Single-line docstring
        else:
            body_start += 1
            while body_start < len(new_lines) and '"""' not in new_lines[body_start]:
                body_start += 1
            if body_start < len(new_lines):
                body_start += 1  # Skip closing """

    # Check if set_rls_context already exists nearby
    nearby = '\n'.join(new_lines[body_start:body_start + 10])
    if 'set_rls_context' not in nearby:
        # Determine indentation from the body
        body_indent = '    '
        if body_start < len(new_lines):
            m = re.match(r'(\s+)', new_lines[body_start])
            if m:
                body_indent = m.group(1)

        rls_line = f'{body_indent}set_rls_context({db_var}, org.organization_id, org.is_platform_superadmin)'
        new_lines.insert(body_start, rls_line)

    return new_lines, True


def process_route_file(filepath):
    """Process a single route file."""
    filename = os.path.basename(filepath)

    with open(filepath) as f:
        content = f.read()

    original = content

    # Step 1: Add imports
    content = add_imports(content)

    # Step 2: Find and update endpoints
    lines = content.split('\n')
    endpoints = find_endpoints('\n'.join(lines))

    # Process endpoints in reverse order so line numbers stay valid
    any_changed = False
    for ep in reversed(endpoints):
        lines, changed = add_org_to_endpoint(lines, ep)
        if changed:
            any_changed = True
            # Re-find endpoints since line numbers shifted
            # (we process in reverse so this is ok)

    content = '\n'.join(lines)

    if content != original:
        save_file(filepath, content)
        print(f"  UPDATED: {filename}")
        return True
    else:
        print(f"  SKIP: {filename} (no changes needed)")
        return False


def remove_legacy_filtering_analytics(filepath):
    """Remove filter_campaigns_by_user from analytics_api.py."""
    with open(filepath) as f:
        content = f.read()

    original = content

    # Remove the filter_campaigns_by_user function definition
    # Find the function and remove it
    pattern = r'\ndef filter_campaigns_by_user\([^)]*\)[^}]*?(?=\n(?:def |class |@|# =))'
    content = re.sub(pattern, '\n# NOTE: filter_campaigns_by_user() removed - RLS handles all tenant filtering now\n', content, flags=re.DOTALL)

    # Remove calls to filter_campaigns_by_user
    content = re.sub(
        r'\s*#?\s*Filter campaigns by user.*\n\s*campaign_id_list\s*=\s*filter_campaigns_by_user\([^)]+\)\n',
        '\n',
        content
    )

    if content != original:
        save_file(filepath, content)
        print(f"  UPDATED: analytics_api.py (legacy filtering removed)")


def remove_legacy_filtering_activity(filepath):
    """Remove allowed_campaign_ids/allowed_customer_ids filtering from activity_api.py."""
    with open(filepath) as f:
        content = f.read()

    original = content

    # Remove blocks that filter by allowed_campaign_ids or allowed_customer_ids
    content = re.sub(
        r'\n\s+# Filter (?:by|based on) allowed (?:campaigns|campaign_ids|customers|customer_ids)[^\n]*\n(?:\s+[^\n]*(?:allowed_campaign_ids|allowed_customer_ids)[^\n]*\n)*',
        '\n',
        content
    )

    if content != original:
        save_file(filepath, content)
        print(f"  UPDATED: activity_api.py (legacy filtering removed)")


# Files to skip (already done or handled by another agent)
SKIP_FILES = {'notification_api.py', 'auth_api.py', '__init__.py'}

# Files that have SaaS-specific auth (different pattern)
SAAS_FILES = {'saas_api.py', 'saas_billing_api.py', 'saas_meta_api.py'}


def main():
    print(f"Phase 5.3+5.4: Apply RLS to Route Files {'[DRY RUN]' if DRY_RUN else ''}")
    print(f"Routes directory: {ROUTES_DIR}")
    print()

    # Get all route files
    route_files = sorted([
        f for f in os.listdir(ROUTES_DIR)
        if f.endswith('.py') and f not in SKIP_FILES and not f.endswith('.backup')
    ])

    print(f"Found {len(route_files)} route files to process")
    print()

    # Process legacy filtering removal first
    analytics_path = os.path.join(ROUTES_DIR, 'analytics_api.py')
    if os.path.exists(analytics_path):
        remove_legacy_filtering_analytics(analytics_path)

    activity_path = os.path.join(ROUTES_DIR, 'activity_api.py')
    if os.path.exists(activity_path):
        remove_legacy_filtering_activity(activity_path)

    # Process all route files
    for filename in route_files:
        filepath = os.path.join(ROUTES_DIR, filename)
        try:
            process_route_file(filepath)
        except Exception as e:
            print(f"  ERROR: {filename}: {e}")

    print()
    print(f"Done. {modified_count} files modified.")


if __name__ == '__main__':
    main()