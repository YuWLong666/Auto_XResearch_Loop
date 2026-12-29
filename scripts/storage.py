"""Read-only artifact catalog validation and explicit, bounded transfer proposals.

This module does not connect to execution hosts, transfer files, or delete data.
A successful plan is neither authorization nor a transfer receipt.
"""
import json
import os
import shutil
from pathlib import Path, PurePosixPath
import re

SMALL_KINDS = ('metrics', 'config', 'manifest', 'report', 'preview')
BULK_KINDS = frozenset(('dataset', 'weights', 'checkpoint', 'predictions',
                        'features', 'activations', 'full_logs'))
_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,119}\Z')


def initial_policy(project_id, root):
    return dict(schema_version=1, project_id=project_id,
                roots=dict(local_project=dict(kind='local', location='.'),
                           execution=dict(kind='remote', location=None)),
                transfer=dict(allowed_kinds=list(SMALL_KINDS), max_file_bytes=None,
                              max_total_bytes=None, max_files=None, max_local_bytes=None,
                              min_free_bytes=0, destination='results/downloads'))


def empty_catalog(project_id):
    return dict(schema_version=1, project_id=project_id, revision=1, artifacts=[])


def _text(v):
    return isinstance(v, str) and bool(v.strip())


def _size(v):
    return type(v) is int and v >= 0


def _relative(value):
    """Canonical relative file/directory syntax, not a URI, glob or shell input."""
    return (_text(value) and not value.startswith('/') and
            not any(c in value for c in '\\:*?[]{}\x00\r\n') and
            all(p not in ('', '.', '..') for p in value.split('/')))


def _within(base, rel):
    if not _relative(rel):
        raise ValueError('requires canonical relative path')
    base = Path(base).resolve()
    target = (base / rel).resolve()
    if not target.is_relative_to(base) or target == base:
        raise ValueError('path escapes configured root')
    return target


def _ref_list(value):
    return isinstance(value, list) and all(_text(x) for x in value) and len(set(value)) == len(value)


def _receipt_ok(root, artifact, copy, errors, project_id):
    """Check available local metadata; size/receipt agreement is not content integrity."""
    prefix = str(artifact.get('id')) + ': local_copy '
    try:
        path = _within(root, copy.get('path'))
        if copy.get('status') == 'partial':
            return
        if not path.is_file():
            errors.append(prefix + 'verified file absent or not a file')
            return
        size = artifact.get('size_bytes')
        if size is not None and path.stat().st_size != size:
            errors.append(prefix + 'size differs from source declaration')
        receipt_path = _within(root, copy.get('receipt_ref'))
        if not receipt_path.is_file():
            errors.append(prefix + 'verification receipt missing')
            return
        # A receipt is small structured metadata, not an arbitrary artifact to load.
        if receipt_path.stat().st_size > 1024 * 1024:
            errors.append(prefix + 'verification receipt exceeds 1 MiB')
            return
        with receipt_path.open('rb') as stream:
            raw = stream.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            errors.append(prefix + 'verification receipt exceeds 1 MiB')
            return
        receipt = json.loads(raw)
        expected = dict(artifact_id=artifact['id'], version=artifact['version'],
                        size_bytes=path.stat().st_size, local_path=copy['path'],
                        source=dict(root=artifact['root'], path=artifact['path']))
        if (not isinstance(receipt, dict) or receipt.get('project_id', project_id) != project_id or
                receipt.get('run_id',artifact.get('run_id')) != artifact.get('run_id') or
                not _size(receipt.get('size_bytes')) or any(receipt.get(k) != v for k, v in expected.items())):
            errors.append(prefix + 'verification receipt identity/size mismatch')
    except (OSError, ValueError, TypeError, KeyError) as exc:
        errors.append(prefix + 'invalid verification: ' + str(exc))


def _local_usage(destination):
    """Count actual regular-file sizes, including unregistered and partial files.

    No symlink following: uncertain occupancy blocks a plan rather than inferring zero.
    Hardlinks count per pathname, conservatively. No file contents are read.
    """
    if not destination.exists():
        return 0, []
    if not destination.is_dir():
        return None, ['download destination is not a directory']
    total, pending = 0, [destination]
    try:
        while pending:
            with os.scandir(pending.pop()) as entries:
                for entry in entries:
                    if entry.is_symlink():
                        return None, ['download tree contains symlink; reconcile storage accounting first']
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(entry.path)
                    elif entry.is_file(follow_symlinks=False):
                        total += entry.stat(follow_symlinks=False).st_size
                    else:
                        return None, ['download tree contains non-regular entry; accounting unavailable']
    except OSError as exc:
        return None, ['download tree cannot be fully inspected: ' + str(exc)]
    return total, []


def inspect(policy, catalog, project_id, run_ids, root):
    """Validate declared identities/paths and available local metadata. Never stat remote."""
    errors, warnings = [], []
    root = Path(root).resolve()
    for label, doc in [('storage policy', policy), ('artifact catalog', catalog)]:
        if not isinstance(doc, dict):
            errors.append(label + ' must be an object')
            continue
        if type(doc.get('schema_version')) is not int or doc.get('schema_version') != 1:
            errors.append(label + ' unsupported schema')
        if doc.get('project_id') != project_id:
            errors.append(label + ' project mismatch')
    if errors:
        return dict(errors=errors, warnings=warnings, scope='Read-only structure check; no remote access or transfer.')
    roots = policy.get('roots')
    if not isinstance(roots, dict):
        errors.append('roots must be an object')
        roots = {}
    for alias, entry in roots.items():
        if not isinstance(alias, str) or not _ID.fullmatch(alias) or not isinstance(entry, dict):
            errors.append('invalid root alias/entry')
            continue
        if entry.get('kind') not in ('local', 'remote'):
            errors.append(alias + ': invalid root kind')
        location = entry.get('location')
        if location is None:
            warnings.append(alias + ': root location not configured')
        elif not _text(location):
            errors.append(alias + ': invalid root location')
        elif entry.get('kind') == 'local' and not Path(location).is_absolute() and not (alias == 'local_project' and location == '.'):
            errors.append(alias + ': local root must be absolute')
    local = roots.get('local_project', {})
    local_location = local.get('location') if isinstance(local, dict) else None
    if (not isinstance(local, dict) or local.get('kind') != 'local' or
            not _text(local_location) or (root if local_location == '.' else Path(local_location).resolve()) != root):
        errors.append('local_project root must match actual project root')
    transfer = policy.get('transfer')
    if not isinstance(transfer, dict):
        errors.append('transfer must be an object')
        transfer = {}
    allowed = transfer.get('allowed_kinds')
    if not _ref_list(allowed):
        errors.append('allowed_kinds must be a unique string list')
    elif any(k not in SMALL_KINDS for k in allowed):
        errors.append('reference planner only allows small artifact kinds')
    for key in ('max_file_bytes', 'max_total_bytes', 'max_files', 'max_local_bytes'):
        value = transfer.get(key)
        if value is None:
            warnings.append(key + ': not configured; transfer planning blocked')
        elif not _size(value):
            errors.append(key + ': must be a nonnegative integer or null')
    if not _size(transfer.get('min_free_bytes', 0)):
        errors.append('min_free_bytes: must be a nonnegative integer')
    try:
        relative = transfer.get('destination')
        destination = _within(root, relative)
        if destination != root/relative:
            raise ValueError('download destination or parent redirects through a symlink')
    except (ValueError, TypeError) as exc:
        errors.append('transfer destination: ' + str(exc))
        destination = None
    local_bytes = None
    if destination is not None:
        local_bytes, scan_errors = _local_usage(destination)
        errors.extend(scan_errors)
    if type(catalog.get('revision')) is not int or catalog['revision'] < 1:
        errors.append('catalog revision must be a positive integer')
    rows = catalog.get('artifacts')
    if not isinstance(rows, list):
        errors.append('artifacts must be a list')
        rows = []
    seen, locations, local_copies = set(), {}, {}
    for a in rows:
        if not isinstance(a, dict):
            errors.append('artifact must be an object')
            continue
        ident = a.get('id')
        if not isinstance(ident, str) or not _ID.fullmatch(ident):
            errors.append('invalid artifact id')
        elif ident in seen:
            errors.append(ident + ': duplicate artifact id')
        else:
            seen.add(ident)
        prefix = str(ident) + ': '
        if a.get('project_id', project_id) != project_id:
            errors.append(prefix + 'artifact project mismatch')
        if a.get('run_id') is not None and (not isinstance(a.get('run_id'), str) or a.get('run_id') not in run_ids):
            errors.append(prefix + 'unknown run_id')
        if not _text(a.get('kind')) or not _text(a.get('version')):
            errors.append(prefix + 'kind/version required')
        if a.get('size_bytes') is not None and not _size(a.get('size_bytes')):
            errors.append(prefix + 'invalid size_bytes')
        if a.get('availability') not in ('available', 'missing', 'unknown'):
            errors.append(prefix + 'invalid availability')
        if a.get('access_status', 'unknown') not in ('accessible', 'inaccessible', 'unknown'):
            errors.append(prefix + 'invalid access_status')
        if a.get('access_status') == 'inaccessible':
            warnings.append(prefix + 'source inaccessible; does not establish missing data')
        if not _ref_list(a.get('derived_from', [])):
            errors.append(prefix + 'invalid derived_from')
        if 'evidence_refs' in a and not _ref_list(a['evidence_refs']):
            errors.append(prefix + 'invalid evidence_refs')
        alias, path = a.get('root'), a.get('path')
        entry = roots.get(alias) if isinstance(alias, str) else None
        if not isinstance(entry, dict):
            errors.append(prefix + 'unknown root alias')
        if not _relative(path):
            errors.append(prefix + 'path must name one relative file, no glob/traversal')
        elif isinstance(entry, dict):
            location = entry.get('location')
            if alias == 'local_project' and entry.get('kind') == 'local' and location == '.':
                location = str(root)
            # Detect alias collisions at the same physical location as well as same alias.
            canonical = (entry.get('kind'), location.rstrip('/') if _text(location) else alias, path)
            if _text(location) and entry.get('kind') == 'local':
                try:
                    source = _within(location, path)
                    canonical = ('local', str(source))
                    if a.get('availability') == 'available':
                        if not source.is_file():
                            errors.append(prefix + 'declared available local source absent/not file')
                        elif a.get('size_bytes') is not None and source.stat().st_size != a['size_bytes']:
                            errors.append(prefix + 'local source size mismatch')
                except (ValueError, OSError) as exc:
                    errors.append(prefix + str(exc))
            if canonical in locations:
                errors.append(prefix + 'source location conflicts with ' + str(locations[canonical]))
            else:
                locations[canonical] = ident
        copy = a.get('local_copy')
        if copy is not None:
            if not isinstance(copy, dict) or copy.get('status') not in ('partial', 'verified'):
                errors.append(prefix + 'invalid local_copy')
            else:
                try:
                    replica = _within(root, copy.get('path'))
                    if destination is None or not replica.is_relative_to(destination) or replica == destination:
                        errors.append(prefix + 'local_copy outside controlled destination')
                    if str(replica) in local_copies:
                        errors.append(prefix + 'local_copy path collision')
                    local_copies[str(replica)] = ident
                except (ValueError, TypeError) as exc:
                    errors.append(prefix + 'invalid local_copy path: ' + str(exc))
                _receipt_ok(root, a, copy, errors, project_id)
    parents = {}
    for a in rows:
        if not isinstance(a, dict) or not isinstance(a.get('id'), str):
            continue
        refs = a.get('derived_from', [])
        if _ref_list(refs):
            if not set(refs) <= seen:
                errors.append(a['id'] + ': unknown derived artifact')
            parents[a['id']] = refs
    visited, active = set(), set()
    def visit(ident):
        if ident in active:
            errors.append('artifact derivation cycle at ' + ident)
            return
        if ident in visited:
            return
        active.add(ident)
        for parent in parents.get(ident, []):
            visit(parent)
        active.remove(ident)
        visited.add(ident)
    for ident in parents:
        visit(ident)
    return dict(errors=errors, warnings=warnings, local_bytes=local_bytes,
                scope='Local metadata/identity check only. Remote locations were not contacted; size/receipt agreement does not prove content integrity.')


def plan_transfer(policy, catalog, artifact_ids, root, project_id=None, run_ids=None):
    """Propose an explicit bounded file list without writing even a destination directory."""
    project_id = project_id if project_id is not None else policy.get('project_id') if isinstance(policy, dict) else None
    # Callers with a project summary should supply its actual run IDs.
    if run_ids is None:
        run_ids = {a['run_id'] for a in catalog.get('artifacts', []) if isinstance(a, dict) and isinstance(a.get('run_id'), str)} if isinstance(catalog, dict) and isinstance(catalog.get('artifacts'), list) else set()
    report = inspect(policy, catalog, project_id, run_ids, root)
    result = dict(status='blocked', execution_requested=False, eligible=[], blocked=[], skipped=[],
                  planned_bytes=0, local_bytes=report.get('local_bytes'), errors=report['errors'], warnings=report['warnings'],
                  scope='Proposal only; no download, copy, directory creation or authorization. Executor must recheck source, sizes, destination and remaining budgets.')
    if not isinstance(artifact_ids, (list, tuple)) or any(not isinstance(x, str) for x in artifact_ids):
        result['errors'].append('artifact_ids must be an explicit string list')
        return result
    requested = list(dict.fromkeys(artifact_ids))
    if not requested:
        result['errors'].append('select explicit artifact IDs')
        return result
    if result['errors']:
        return result
    transfer = policy['transfer']
    if any(transfer.get(k) is None for k in ('max_file_bytes', 'max_total_bytes', 'max_files', 'max_local_bytes')):
        result['blocked'] = [dict(artifact_id=i, reason='configure file/batch/count/cumulative-local transfer budgets first') for i in requested]
        return result
    rows = {a['id']: a for a in catalog['artifacts']}
    root = Path(root).resolve()
    for ident in requested:
        a = rows.get(ident)
        reason = None
        if a is None:
            reason = 'unknown artifact ID'
        elif (a.get('local_copy') or {}).get('status') == 'verified':
            result['skipped'].append(dict(artifact_id=ident, reason='local replica and identity/size receipt checked; content integrity not inferred'))
            continue
        elif not policy['roots'][a['root']].get('location'):
            reason = 'source root location not configured'
        elif a['availability'] != 'available':
            reason = 'source availability not established'
        elif policy['roots'][a['root']]['kind'] == 'local':
            result['skipped'].append(dict(artifact_id=ident, reason='source already local; no download proposed'))
            continue
        elif a['kind'] in BULK_KINDS or a['kind'] not in transfer['allowed_kinds']:
            reason = 'bulk or non-allowlisted artifact stays at source; request a small derived summary/preview'
        elif a.get('access_status') == 'inaccessible':
            reason = 'source inaccessible; reconcile access, do not label it missing'
        elif a.get('size_bytes') is None:
            reason = 'source size unknown; obtain metadata before transfer'
        elif a['size_bytes'] > transfer['max_file_bytes']:
            reason = 'single-file budget exceeded'
        elif a.get('local_copy') is not None:
            reason = 'existing partial replica needs explicit adapter reconciliation'
        if reason:
            result['blocked'].append(dict(artifact_id=ident, reason=reason))
            continue
        rel = str(PurePosixPath(transfer['destination']) / ident / PurePosixPath(a['path']).name)
        try:
            destination = _within(root, rel)
            lexical = root / rel
            if lexical.exists() or lexical.is_symlink() or destination.exists():
                reason = 'destination exists; no overwrite or unverified reuse'
            else:
                for parent in lexical.parents:
                    if parent == root:
                        break
                    if parent.exists() and not parent.is_dir():
                        reason = 'destination parent is not a directory'
                        break
        except (ValueError, OSError) as exc:
            reason = str(exc)
        if reason:
            result['blocked'].append(dict(artifact_id=ident, reason=reason))
            continue
        result['eligible'].append(dict(artifact_id=ident, version=a['version'],
                                       source=dict(root=a['root'], location=policy['roots'][a['root']]['location'], path=a['path']),
                                       destination=rel, size_bytes=a['size_bytes']))
    total = sum(a['size_bytes'] for a in result['eligible'])
    if len(result['eligible']) > transfer['max_files'] or total > transfer['max_total_bytes']:
        result['blocked'].extend(dict(artifact_id=a['artifact_id'], reason='selected file set exceeds total/count budget') for a in result['eligible'])
        result['eligible'] = []
        total = 0
    reason = None
    if result['eligible']:
        if report.get('local_bytes') is None:
            reason = 'local storage occupancy unknown'
        elif report['local_bytes'] + total > transfer['max_local_bytes']:
            reason = 'projected cumulative local storage cap exceeded'
        else:
            try:
                free = shutil.disk_usage(root).free
                result['disk_free_bytes'] = free
                if free - total < transfer.get('min_free_bytes', 0):
                    reason = 'projected disk free space below configured reserve'
            except OSError:
                reason = 'local free space unknown'
    if reason:
        result['blocked'].extend(dict(artifact_id=a['artifact_id'], reason=reason) for a in result['eligible'])
        result['eligible'] = []
        total = 0
    result['planned_bytes'] = total
    result['status'] = 'blocked' if result['blocked'] else 'eligible'
    return result
