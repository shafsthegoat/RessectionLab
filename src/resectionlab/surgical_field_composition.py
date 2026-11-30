"""Conservative source identification for the current free liquid."""


PROPERTY = 'fieldCompositionV1'
REVISION = 1
MODELED_BLOOD = 'modeled-blood'


def initialize(engine):
    declaration = engine.scene.properties.get('operativeExposureV1', {})
    if 'fieldCompositionRevision' not in declaration:
        return
    revision = declaration['fieldCompositionRevision']
    if type(revision) is not int or revision != REVISION or 'vesselBleedingV1' not in engine.scene.properties:
        raise ValueError('FIELD_COMPOSITION_UNSUPPORTED_DECLARATION')
    engine.state[PROPERTY] = None


def deposit_unclassified(state):
    """A positive deposit that can contain irrigant or other untyped liquid."""
    if PROPERTY in state:
        state[PROPERTY] = None


def deposit_blood(state):
    """Called at a typed, positive free-cell deposit, before the write."""
    if PROPERTY in state and state[PROPERTY] is None and not any(state['fluid'].values()):
        state[PROPERTY] = MODELED_BLOOD


def clear_dry(state):
    if state.get(PROPERTY) == MODELED_BLOOD and not any(state['fluid'].values()):
        state[PROPERTY] = None


def view(engine, state_id):
    if PROPERTY not in engine.state:
        return {}
    return {PROPERTY: {'revision': REVISION, 'sceneId': engine.scene.identity, 'stateId': state_id,
                       'source': MODELED_BLOOD if engine.state[PROPERTY] == MODELED_BLOOD else None}}
