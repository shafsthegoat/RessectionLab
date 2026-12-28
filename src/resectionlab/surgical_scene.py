"""Source-preserving material adapters for the instrument workbench.

Simulation cells are whole affine cells. Material ownership is distinct from
annotation membership. Names never determine a tool's mechanical behavior.
"""
from __future__ import annotations

from dataclasses import dataclass
import contextlib
import contextvars
import copy
import marshal
from types import MappingProxyType
import numpy as np
from . import reference_paths
from .core import array_digest, immutable_array, semantic_digest, thaw_json

MATERIALS = ('unknown', 'bone', 'soft_tissue', 'tumor', 'membrane', 'vessel', 'fluid', 'functional_region')
KINDS = {'skull': 'bone', 'brain': 'soft_tissue', 'tissue': 'soft_tissue', 'tumor': 'tumor',
         'dura': 'membrane', 'membrane': 'membrane', 'vessels': 'vessel', 'vessel': 'vessel',
         'artery': 'vessel', 'vein': 'vessel', 'sinus': 'vessel', 'bone': 'bone', 'soft_tissue': 'soft_tissue'}


def explicitly_protected(declaration):
    for flag in ('protected', 'critical'):
        if flag in declaration and type(declaration[flag]) is not bool:
            raise ValueError('Explicit anatomical protection flags must be boolean')
    return any(declaration.get(flag) is True for flag in ('protected', 'critical'))


_metadata_scope = contextvars.ContextVar('surgical_scene_metadata_scope', default=None)
_SCENE_CHANGED = 'Source scene changed; construct a newly versioned scene before cached replay'


@contextlib.contextmanager
def metadata_scope():
    """Prove each scene's metadata unchanged once per engine action instead of at every check.

    ``require_cache_source`` re-encodes a scene's regions, source and properties (2.6 ms for a real
    head, called eight times in a held 0.1 s step at 40 Hz). Inside this scope the first proof of a scene
    stands for its later checks. Before control passes to a caller's ``check`` callback (the one place
    foreign code runs mid-action; ``metadata_scope_boundary``) and at the end of the scope, every scene
    whose check was answered from that proof is proved again and an edited one raises the same
    ``Source scene changed`` error. So an edit made by engine code during the action still fails the
    action before its result leaves the scope, and an edit made by a callback is caught at the next
    check, before the source is used, as before. What differs is only where an edit made by engine code
    is reported: at the next boundary or the end of the action rather than at the next check. Scopes
    nest; an inner one shares the outer one's proofs. ``RESECTIONLAB_REFERENCE_PATHS=scene-check-scope``
    proves at every check.
    """
    if reference_paths.use_reference('scene-check-scope') or _metadata_scope.get() is not None:
        yield
        return
    scope = {}
    token = _metadata_scope.set(scope)
    failed = False
    try:
        yield
    except BaseException:
        failed = True
        raise
    finally:
        _metadata_scope.reset(token)
        if not failed:
            _reprove(scope)


def _reprove(scope):
    rows = list(scope.values())
    scope.clear()
    for scene, answered in rows:
        if answered[0] and not scene._metadata_proof(scene._metadata_payload()):
            raise ValueError(_SCENE_CHANGED)


def metadata_scope_boundary():
    """Re-prove every scene answered from an earlier proof and forget the proofs (see metadata_scope)."""
    scope = _metadata_scope.get()
    if scope:
        _reprove(scope)


def metadata_scope_open():
    """True inside a metadata scope (the live loop's outer scope included)."""
    return _metadata_scope.get() is not None


def metadata_recheck(scene):
    """Discard this scene's cached proof and validate its live source and bindings."""
    scope = _metadata_scope.get()
    if scope is not None:
        scope.pop(id(scene), None)
    scene.require_cache_source()


@contextlib.contextmanager
def metadata_scope_suspended():
    """Prove and forget any held proofs before entering code outside the scope."""
    scope = _metadata_scope.get()
    if scope is None:
        yield
        return
    _reprove(scope)
    token = _metadata_scope.set(None)
    try:
        yield
    finally:
        _metadata_scope.reset(token)


def metadata_checkpoint():
    """The end-of-action proof of ``metadata_scope``, keeping the proofs for the checks that follow.

    A live loop (surgical_live_loop) holds one metadata scope across its quanta; the engine's and the
    bridge's own scopes nest in it and so do not prove at their exit. Before each quantum's result or
    shown state leaves the loop, this does what the end of an action's scope does: every scene whose
    check was answered from an earlier proof is proved again, and an edited one raises the same
    ``Source scene changed`` error before the result is published. Unlike the end of a scope the proofs
    are kept, so the next quantum's first check is answered from this proof instead of proving anew
    (and is itself proved at that quantum's checkpoint). Between a checkpoint and the next quantum only
    the loop's own code runs on this thread. Outside a scope this does nothing.
    """
    scope = _metadata_scope.get()
    if not scope:
        return
    for scene, answered in list(scope.values()):
        if answered[0]:
            if not scene._metadata_proof(scene._metadata_payload()):
                scope.clear()
                raise ValueError(_SCENE_CHANGED)
            answered[0] = False


@dataclass
class SurgicalScene:
    labels: np.ndarray
    affine: np.ndarray
    regions: list[dict]
    source: dict
    properties: dict

    def __post_init__(self):
        labels = np.asarray(self.labels)
        a = np.asarray(self.affine, float)
        if labels.ndim != 3 or labels.dtype.kind not in 'iu' or labels.min() < 0:
            raise ValueError('A nonnegative 3D categorical volume is required')
        if a.shape != (4, 4) or not np.isfinite(a).all() or abs(np.linalg.det(a[:3, :3])) < 1e-9 or not np.allclose(a[3], [0, 0, 0, 1]):
            raise ValueError('A nonsingular affine in RAS millimeters is required')
        if labels.size > 128_000_000:
            raise ValueError('Simulation grid exceeds 128 million cells; choose a smaller declared resolution')
        self.regions = copy.deepcopy(self.regions)
        ids = [r['id'] for r in self.regions]
        if len(set(ids)) != len(ids) or any(type(i) is not int or not 1 <= i < 65536 for i in ids):
            raise ValueError('Region IDs must be distinct positive uint16 values')
        if any(r['material'] not in MATERIALS for r in self.regions) or not set(np.unique(labels)) <= {0, *ids}:
            raise ValueError('Every occupied label requires a declared material, including unknown')
        self.labels = immutable_array(labels, np.uint16)
        self.affine = immutable_array(a, np.float64)
        self.inverse = immutable_array(np.linalg.inv(a))
        self.spacing = immutable_array(np.linalg.norm(a[:3, :3], axis=0))
        self.voxel_mm3 = abs(float(np.linalg.det(a[:3, :3])))
        self.source = copy.deepcopy(self.source)
        self.properties = copy.deepcopy(self.properties)
        self._validate_properties()
        self.identity = semantic_digest({'labels': array_digest(self.labels), 'affine': a.tolist(),
                                         'regions': self.regions, 'source': self.source, 'properties': self.properties})
        # Prototyping code may still edit metadata explicitly. Disposable
        # performance caches must refuse such an unversioned source edit.
        self._cache_arrays = tuple((v, v.shape, v.dtype.str, v.strides)
                                   for v in (self.labels, self.affine, self.inverse, self.spacing))
        self._cache_identity = self.identity
        self._cache_voxel_mm3 = self.voxel_mm3
        if 'sourcePialBoundaryV1' in self.properties:
            from .surgical_pial_boundary import bind as bind_pial_boundary
            bind_pial_boundary(self)
        self._cache_metadata = semantic_digest(self._metadata_payload())
        # Optional exact source-mask evidence belongs to the case adapter,
        # independently of later categorical ownership. Bare categorical scenes
        # cannot reconstruct it and retain an explicit unknown value.
        self._original_target_memberships = None
        self._original_target_proof = None

    def require_cache_source(self):
        from .surgical_planning_admission import validate_source_binding
        validate_source_binding(self)
        if hasattr(self, '_vessel_source_wall_proof'):
            from .surgical_vessel_surface import require_binding
            require_binding(self)
        if 'sourcePialBoundaryV1' in self.properties or hasattr(self, '_source_pial_proof'):
            from .surgical_pial_boundary import require_binding
            require_binding(self)
        arrays = (self.labels, self.affine, self.inverse, self.spacing)
        if (self.identity != self._cache_identity or self.voxel_mm3 != self._cache_voxel_mm3 or any(
                current is not original or current.shape != shape or current.dtype.str != dtype or current.strides != strides
                for current, (original, shape, dtype, strides) in zip(arrays, self._cache_arrays))
                or not self._metadata_unchanged()):
            raise ValueError(_SCENE_CHANGED)
        proof = self._original_target_proof
        if proof is None:
            if self._original_target_memberships is not None:
                raise ValueError('Original target source membership binding changed')
        elif (self._original_target_memberships is not proof[0] or proof[1] != self.identity
                or any(self.source.get('annotationHashes', {}).get(name) != mask_hash
                    or self._original_target_memberships.get(name) is not ids
                    or ids.flags.writeable or (ids.shape, ids.dtype.str, ids.strides) != layout
                    for name, mask_hash, ids, layout in proof[2])):
            raise ValueError('Original target source membership binding changed')

    def _metadata_unchanged(self):
        """The source metadata identity, proved cheaply when possible.

        The metadata is re-encoded with ``marshal`` format 2, which writes every
        builtin value with its exact type and bits, refuses anything else, and
        (unlike format 3+) writes no reference-count-dependent back-references.
        Bytes equal to an encoding whose digest was already verified decode to
        the same values, so their digest is the same; any difference (including
        mere reordering) falls back to the digest itself.
        ``RESECTIONLAB_REFERENCE_PATHS=scene-metadata`` always digests.
        """
        value = self._metadata_payload()
        if reference_paths.use_reference('scene-metadata'):
            return semantic_digest(value) == self._cache_metadata
        scope = _metadata_scope.get()
        row = scope.get(id(self)) if scope is not None else None
        if row is not None and row[0] is self:
            row[1][0] = True  # Answered from this scope's proof; proved again later (metadata_scope).
            return True
        unchanged = self._metadata_proof(value)
        if unchanged and scope is not None:
            scope[id(self)] = (self, [False])
        return unchanged

    def _metadata_payload(self):
        properties = self.properties
        if hasattr(self, '_source_pial_proof'):
            # The scene ID hashes the full source. Its validated immutable
            # geometry strings can be proved by identity at action boundaries.
            from .surgical_pial_boundary import PROPERTY, require_binding
            require_binding(self)
            declaration = {key: value for key, value in properties[PROPERTY].items() if key != 'arrays'}
            properties = {**properties, PROPERTY: declaration}
        return [self.regions, self.source, properties]

    def _metadata_proof(self, value):
        try:
            encoded = marshal.dumps(value, 2)
        except (ValueError, TypeError, RecursionError):
            encoded = None
        if encoded is not None and encoded == self.__dict__.get('_cache_metadata_encoding'):
            return True
        unchanged = semantic_digest(value) == self._cache_metadata
        if unchanged and encoded is not None:
            self._cache_metadata_encoding = encoded
        return unchanged

    def _validate_properties(self):
        """Reject invalid explicit physics before any transition can run."""
        if 'sourcePialBoundaryV1' in self.properties:
            from .surgical_pial_boundary import validate as validate_pial_boundary
            validate_pial_boundary(self)
        from .surgical_physics import validate_tissue_physics
        validate_tissue_physics(self)
        from .surgical_physics_v2 import validate
        validate(self)
        from .surgical_cusa_v3 import validate as validate_cusa
        validate_cusa(self)
        # Reject a continuum declaration even when its required V2 parent is
        # missing; it must never silently fall through to historical mechanics.
        from .surgical_continuum import validate as validate_continuum
        validate_continuum(self)
        from .surgical_mechanical_exposure import validate as validate_mechanical_exposure
        validate_mechanical_exposure(self)
        from .surgical_planar_maneuver import validate as validate_planar_maneuver
        validate_planar_maneuver(self)
        from .surgical_vascular_graph import validate as validate_vascular_graph
        validate_vascular_graph(self)
        if 'vesselLumenV1' in self.properties:
            from .surgical_vessel_lumen import validate as validate_vessel_lumen
            validate_vessel_lumen(self)
        from .surgical_bipolar_thermal import validate as validate_bipolar_thermal
        validate_bipolar_thermal(self)
        def cell(value):
            if type(value) is not int or not 0 <= value < self.labels.size:
                raise ValueError('Property cell must index this source grid')
        for field in ('attachments', 'strands', 'bleedingSources', 'functionalEvidence'):
            records = self.properties.get(field, [])
            if not isinstance(records, list): raise ValueError(field + ' must be a list')
            ids = set()
            for row in records:
                if not isinstance(row, dict) or not isinstance(row.get('id'), str) or row['id'] in ids:
                    raise ValueError(field + ' requires distinct string IDs')
                ids.add(row['id'])
                if 'cell' in row: cell(row['cell'])
                for value in row.get('cells', []): cell(value)
                if field in ('attachments', 'strands') and not row.get('cells'):
                    raise ValueError(field + ' requires declared source cells')
                if field in ('bleedingSources', 'functionalEvidence') and 'cell' not in row:
                    raise ValueError(field + ' requires a declared source cell')
                for name in ('rateMm3PerSecond', 'coagulationExposure', 'reservoirMm3', 'exposure'):
                    if name in row and (type(row[name]) not in (int, float) or not np.isfinite(row[name]) or row[name] < 0):
                        raise ValueError(name + ' must be finite and nonnegative')
                if field == 'functionalEvidence' and row.get('probe') not in ('cortical', 'subcortical'):
                    raise ValueError('Functional evidence requires declared cortical/subcortical coverage')
        for value in self.properties.get('boneAnchors', []): cell(value)
        from .surgical_milling import resolve_contract
        resolve_contract(self)

    @property
    def shape(self): return self.labels.shape

    def points(self, ids):
        indices = np.column_stack(np.unravel_index(np.asarray(ids, dtype=np.int64), self.shape))
        return indices @ self.affine[:3, :3].T + self.affine[:3, 3]

    def descriptor(self):
        from .surgical_environment import descriptor
        return {'sceneId': self.identity, 'shape': list(self.shape), 'affine': self.affine.tolist(),
                'environment': descriptor(self),
                'regions': copy.deepcopy(self.regions), 'source': copy.deepcopy(self.source),
                'resolutionMm': self.spacing.tolist(), 'frame': 'RAS+', 'units': 'mm',
                'approximations': ['whole-cell removal', ('continuous coupled displacement with shared grid raster' if self.properties.get('tissuePhysicsV2') else 'reversible lattice patch displacement'),
                                   'geometric contact; no calibrated force or clinical risk']}


def from_case(case, mapping=None):
    """Adapt declared source labels; last region wins only in the explicit map."""
    if case.frame not in ('RAS+', 'LPS+'):
        raise ValueError('Declare a RAS+ or LPS+ source frame')
    layers = thaw_json(case.metadata).get('anatomy_layers', {})
    masks = dict(case.compartments)
    if case.brain_mask is not None and 'brain' not in masks:
        masks = {'brain': case.brain_mask, **masks}
    # Bundle JSON canonicalization sorts dictionary keys. Explicit ownership
    # order must survive saving; it cannot depend on insertion/alphabetic order.
    adapter = thaw_json(case.metadata).get('surgical_adapter') or {}
    precedence = adapter.get('ownershipPrecedence')
    if precedence is not None:
        if len(precedence) != len(masks) or set(precedence) != set(masks):
            raise ValueError('Saved ownership precedence must name every annotation exactly once')
        masks = {name: masks[name] for name in precedence}
    if not masks:
        raise ValueError('No segmentation supplied; import a labelmap or assign regions first')
    declared_materials = adapter.get('materialByRegion')
    if not mapping and declared_materials is not None:
        if (not isinstance(declared_materials, dict) or set(declared_materials) != set(masks)
                or any(value not in MATERIALS for value in declared_materials.values())):
            raise ValueError('Saved material declarations must name every source region with a supported material')
    regions = mapping or [{'id': i + 1, 'name': name, 'material': (declared_materials[name] if declared_materials is not None else KINDS.get(layers.get(name, {}).get('kind'), 'unknown')),
                           'target': layers.get(name, {}).get('kind') == 'tumor',
                           'color': layers.get(name, {}).get('color', '#92a7b8')}
                          for i, name in enumerate(masks)]
    if len(regions) != len(masks) or {r['name'] for r in regions} != set(masks):
        raise ValueError('Mapping must name every source region exactly once')
    labels = np.zeros(case.mri.shape, np.uint16)
    for r in regions:
        labels[masks[r['name']]] = r['id']
    # Exclusion membership is independent of categorical material ownership.
    # Only an explicit declaration grants protection; names/kinds do not.
    # A source provenance marker (cranialPlanningCandidateV1) is a label: the
    # declarations of a marked source become real protection like any other.
    properties = thaw_json(case.metadata).get('surgical_properties', {})
    protected = []
    for r in regions:
        layer = layers.get(r['name'], {})
        declared = [explicitly_protected(row) for row in (r, layer)]
        if not any(declared):
            continue
        protected.append({'structureId': r.get('structureId', layer.get('structure_id', r['name'])),
            'cells': np.flatnonzero(masks[r['name']]).tolist(),
            'provenance': 'Explicit protected source annotation; mask=' + array_digest(masks[r['name']]),
            'reviewStatus': layer.get('review_status', 'unreviewed'), 'displayName': r['name']})
    affine = case.affine.copy()
    if case.frame == 'LPS+': affine = np.diag([-1., -1., 1., 1.]) @ affine
    cranial_source = {}
    if 'sourcePialBoundaryV1' in properties:
        base = case.to_manifest(include_hash=False)
        base['metadata']['surgical_properties'].pop('sourcePialBoundaryV1')
        base['revision'] -= 1
        cranial_source['sourcePialBoundaryBaseCaseHash'] = semantic_digest(base)
    procedure_adapter = thaw_json(case.metadata).get('surgical_adapter') or {}
    if 'surgicalProcedurePolicyV1' in properties or procedure_adapter.get('type') == 'generated-engineering-control':
        generated_refs = bool(case.source_refs) and all(ref.provenance == 'simulated' and
            ref.uri.startswith('synthetic://') for ref in case.source_refs)
        cranial_source['procedurePolicySourceClass'] = 'generated-engineering' if generated_refs else 'acquired-or-unknown'
    if 'surgicalProcedurePolicyV1' in properties:
        # The procedure declaration is metadata, hence part of caseHash. Bind
        # the complete case before that declaration to avoid a hash cycle while
        # retaining image pixels, masks, acquisition references and assumptions.
        procedure_base = case.to_manifest(include_hash=False)
        procedure_base['metadata']['surgical_properties'].pop('surgicalProcedurePolicyV1')
        cranial_source['procedurePolicyBaseCaseHash'] = semantic_digest(procedure_base)
    declarations = [name for name in ('cranialAccessV1', 'cranialMillingV1') if name in properties]
    if declarations:
        # The contract is stored in metadata, which also contributes to the
        # full case hash. Bind its predeclaration case without a hash cycle.
        # Every array, affine and all other metadata remain in this manifest.
        base = case.to_manifest(include_hash=False)
        if len(declarations) != 1:
            raise ValueError('CRANIAL_ACCESS_MULTIPLE_METHODS: choose one versioned opening method')
        base['metadata']['surgical_properties'].pop(declarations[0])
        field = 'cranialAccessBaseCaseHash' if declarations[0] == 'cranialAccessV1' else 'cranialMillingBaseCaseHash'
        cranial_source[field] = semantic_digest(base)
    scene = SurgicalScene(labels, affine, regions, {'caseHash': case.semantic_hash, 'caseId': case.case_id,
        **cranial_source,
        'provenance': 'source annotations and declared cached estimates',
        'adapter': thaw_json(case.metadata).get('surgical_adapter'),
        'annotationHashes': {name: array_digest(mask) for name, mask in masks.items()},
        **({'protectedAnatomyV1': protected} if protected else {}),
        'overlapRule': 'last mapped region owns the material; original memberships retained',
        **({'workingGridRefinement': thaw_json(case.metadata['working_grid_refinement'])}
           if 'working_grid_refinement' in case.metadata else {})}, properties)
    _bind_original_target_memberships(scene, {r['name']: immutable_array(
        np.flatnonzero(masks[r['name']]), np.int64) for r in regions if r.get('target')})
    from .surgical_vessel_rods import MODEL
    if properties.get('gliomaMaterialsV1', {}).get('vesselMotionModel') == MODEL and case.vascular_probabilities:
        from .surgical_vessel_surface import bind_case
        bind_case(scene, case)
    if 'nativeWall' in adapter:
        from .surgical_patient_wall import validate_saved_wall
        validate_saved_wall(scene, case, adapter['nativeWall'])
    from .surgical_planning_admission import bind_case_source
    bind_case_source(scene, case)
    if 'recordedSequentialEpisodeV1' in case.metadata:
        from .surgical_recorded_sequential import restore_recorded_source
        return restore_recorded_source(case, scene, mapping)
    return scene


def _bind_original_target_memberships(scene, memberships):
    """Adapter-only binding of bytes-backed immutable source-cell indices."""
    retained = memberships if isinstance(memberships, MappingProxyType) else MappingProxyType(dict(memberships))
    scene._original_target_memberships = retained
    scene._original_target_proof = (retained, scene.identity, tuple(
        (name, scene.source['annotationHashes'][name], ids, (ids.shape, ids.dtype.str, ids.strides))
        for name, ids in retained.items()))


def original_target_memberships(scene):
    """Exact original active target masks, or None for missing source evidence.

    Values are immutable sorted flat source IDs. Union them before counting;
    distinct source targets may overlap. This does not infer target membership
    from categorical material labels or grant removal eligibility.
    """
    scene.require_cache_source()
    retained = scene._original_target_memberships
    names = {r['name'] for r in scene.regions if r.get('target')}
    if retained is None or not names <= retained.keys():
        return None
    return MappingProxyType({name: retained[name] for name in sorted(names)})


def propagate_original_target_memberships(source, target):
    """Share validated source IDs across an unchanged-grid environment adapter."""
    source.require_cache_source()
    retained = source._original_target_memberships
    names = {r['name'] for r in target.regions if r.get('target')}
    if (retained is not None and names <= retained.keys() and target.shape == source.shape
            and np.array_equal(target.affine, source.affine)
            and target.source.get('annotationHashes') == source.source.get('annotationHashes')):
        _bind_original_target_memberships(target, retained)
    from .surgical_planning_admission import propagate_source_binding
    propagate_source_binding(source, target)
    if hasattr(source, '_vessel_source_walls'):
        from .surgical_vessel_surface import propagate_binding
        propagate_binding(source, target)
    return target


def engineering_scene():
    labels = np.zeros((64, 56, 48), np.uint16)
    labels[6:25, 8:27, 20:24] = 1
    labels[32:55, 8:29, 20:34] = 2
    labels[38:49, 14:25, 24:31] = 3
    labels[6:25, 35:49, 22:23] = 4
    labels[33:52, 38:40, 22:24] = 5
    regions = [{'id': i, 'name': name, 'material': material, 'target': i == 3, 'color': color}
               for i, name, material, color in [(1, 'Tile 17', 'bone', '#e5d6b8'),
               (2, 'Block Q', 'soft_tissue', '#c799b0'), (3, 'Insert 9', 'tumor', '#db6b95'),
               (4, 'Sheet A', 'membrane', '#82c8d8'), (5, 'Strand B', 'vessel', '#e7645c')]]
    from .surgical_effects import fixture_properties
    return SurgicalScene(labels, np.eye(4), regions, {'caseId': 'instrument-engineering-fixture', 'evidenceClass': 'generated-engineering',
        'provenance': 'explicit generated engineering geometry; not patient anatomy'},
        fixture_properties(labels))
