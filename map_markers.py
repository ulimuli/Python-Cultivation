"""Read-only camera snapshots of convoy positions at unchanged world state."""
from types import MappingProxyType, MethodType
import weakref

from hub_trade import HubTrade


def _callable_identity(callback):
    return id(callback.__func__) if isinstance(callback, MethodType) else id(callback)


def _readonly(markers):
    # Shipment records remain live, so cargo/tooltips stay current without
    # recalculating positions. Camera code cannot edit the mapping or its lists.
    return MappingProxyType({coord: tuple(rows) for coord, rows in markers.items()})


class CameraMarkerCache:
    """Reuse positions, never simulation work or caravan accounting.

    Every read compares the exact fields used by HubTrade.position. This catches
    same-clock departures, returns, escort-rank changes and direct save restore,
    without adding a revision protocol to the simulation. Historical dense maps,
    custom marker providers and legacy physical paths use the uncached reader.
    """
    MAX_OVERRIDES = 4096

    def __init__(self):
        self.clear()
        self.hits = self.misses = self.fallbacks = 0

    def clear(self):
        self._network = self._key = self._markers = None

    def stats(self):
        return {'hits': self.hits, 'misses': self.misses, 'fallbacks': self.fallbacks,
                'positions': len(self._markers) if self._markers is not None else 0}

    def markers(self, network):
        key = self._fingerprint(network)
        if key is None:
            self.clear()
            self.fallbacks += 1
            return _readonly(network.markers())
        if self._network is not None and self._network() is network and key == self._key:
            self.hits += 1
            return self._markers
        self.misses += 1
        markers = _readonly(network.markers())
        self._network = weakref.ref(network)
        self._key, self._markers = key, markers
        return markers

    @classmethod
    def _fingerprint(cls, network):
        local = network.local
        economy = local.world_economy
        geography = economy.geography
        terrain = getattr(geography, 'terrain', None)
        marker_reader = network.markers
        if (not isinstance(marker_reader, MethodType) or marker_reader.__func__ is not HubTrade.markers
                or not getattr(terrain, 'is_chunked', False)
                or not getattr(geography, 'chunked', False)
                or economy.generation < 7
                or len(terrain._overrides) > cls.MAX_OVERRIDES):
            return None
        shipments, active_routes = [], set()
        for ident, shipment in network.shipments.items():
            route = shipment['route']
            active_routes.add(route)
            shipments.append((ident, id(shipment), route, shipment['source'], shipment['stage'],
                              shipment['depart_day'], shipment['arrival_day'], shipment['guard_rank']))
        routes = []
        for ident in sorted(active_routes):
            route = network.routes[ident]
            # A historical path can be edited in place, including its timed
            # steps. Hashing every path per wheel event defeats camera caching.
            if route.get('legacy_travel'):
                return None
            routes.append((ident, id(route), route['a'], route['b'],
                           tuple(route['start']), tuple(route['end'])))
        return (id(local), id(economy), id(geography), id(terrain), id(geography.layout),
                id(network.routes), id(network.shipments), local.economy_time,
                economy.generation, geography.travel_version,
                tuple(shipments), tuple(routes), tuple(sorted(terrain._overrides.items())),
                _callable_identity(network.position), _callable_identity(network._travel_path),
                _callable_identity(geography.route), _callable_identity(geography.wall))
