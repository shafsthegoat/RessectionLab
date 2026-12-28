"""Read audit of the view builders the live view delta may skip (surgical_view_delta.BUILT).

``poisoned(engine, keep)`` is a fork whose state keys outside ``keep`` (and whose ``actions`` and ``history``
unless kept) are replaced by values that raise on any use: reading, iterating, comparing, hashing, testing
truth or taking an attribute. A builder that returns the same value on such a fork as on the engine itself
read nothing but ``keep``. ``discover(builder, engine)`` drops keys one at a time while the builder's value stays
the same; it lists what the builder needs on this state's code path, which the declarations in
surgical_view_delta must cover. Development and tests only; nothing in the engine uses it.
"""
import copy
import json

ENGINE_LEDGERS = ('actions', 'history')


class PoisonRead(Exception):
    def __init__(self, key):
        super().__init__(f'view builder read undeclared state key {key!r}')
        self.key = key


class Poison:
    __slots__ = ('_key',)

    def __init__(self, key):
        object.__setattr__(self, '_key', key)

    def _fail(self, *unused, **unused_named):
        raise PoisonRead(object.__getattribute__(self, '_key'))

    def __getattr__(self, name):
        raise PoisonRead(object.__getattribute__(self, '_key'))

    __getitem__ = __setitem__ = __delitem__ = __iter__ = __len__ = __contains__ = __bool__ = _fail
    __eq__ = __ne__ = __lt__ = __le__ = __gt__ = __ge__ = __hash__ = __call__ = _fail
    __add__ = __radd__ = __sub__ = __rsub__ = __mul__ = __rmul__ = __truediv__ = __float__ = __int__ = _fail
    __index__ = __reversed__ = __copy__ = __deepcopy__ = __reduce__ = __reduce_ex__ = __array__ = _fail


def poisoned(engine, keep):
    """A fork of ``engine`` whose state keys (and ledgers) outside ``keep`` raise on any use."""
    other = copy.copy(engine)
    other.state = {key: value if key in keep else Poison(key) for key, value in engine.state.items()}
    for name in ENGINE_LEDGERS:
        if name not in keep:
            other.__dict__[name] = Poison(name)
    # Per-engine caches keyed on state are dropped so the fork answers from its own state.
    for name in ('_occupancy_cache', '_removed_ids_proof', '_occupancy_pin'):
        if name in other.__dict__:
            other.__dict__[name] = None
    return other


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), default=repr)


def discover(builder, engine):
    """State keys (and engine ledgers) that ``builder(engine)`` needs on this state's code path.

    Starting from every key, each key in turn is poisoned for good when the builder, with it and every key
    already dropped poisoned, still returns exactly (canonical JSON) the value it returns on ``engine``. So
    with every key outside the result poisoned at once, the builder runs and returns the same value: it did
    not use them. Returns the keys and the builder's value on ``engine``.
    """
    expected = _canonical(builder(engine))
    keep = set(engine.state) | set(ENGINE_LEDGERS)
    for key in sorted(keep, key=str):
        trial = keep - {key}
        try:
            same = _canonical(builder(poisoned(engine, trial))) == expected
        except Exception:
            same = False
        if same:
            keep = trial
    if _canonical(builder(poisoned(engine, keep))) != expected:
        raise AssertionError('read audit is not reproducible')
    return frozenset(keep), json.loads(expected)
