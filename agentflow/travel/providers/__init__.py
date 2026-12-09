"""Vendor clients behind the Protocols in `base.py`.

`default_travel_providers(db)` is what the API wires into the workflow executor:
one shared `httpx.AsyncClient`, five vendor clients that read their keys from
settings, and the Mongo handle SerpApi needs for its response cache.
"""

from typing import Any

from agentflow.travel.providers.base import (  # noqa: F401
    FlightBookingProvider,
    FlightSearchProvider,
    GeoProvider,
    HotelProvider,
    PlacesProvider,
    TravelProviders,
    WeatherProvider,
)


def default_travel_providers(db: Any = None, client: Any = None) -> TravelProviders:
    """Build the production provider set from settings.

    * `db` enables the SerpApi response cache (None: no caching).
    * `client` lets a caller supply the shared `httpx.AsyncClient`, e.g. one built
      on `httpx.MockTransport`; by default one is created and kept on the returned
      object so `close_travel_providers` can close it.

    A provider whose key is missing is still returned: its `available()` is False
    and the agents skip it with a warning rather than failing the workflow.
    """
    # Imported here so `import agentflow.travel.providers` stays cheap and the
    # Protocol re-exports above work even if a vendor module has a problem.
    from agentflow.travel.providers._http import new_client
    from agentflow.travel.providers.duffel import DuffelFlights
    from agentflow.travel.providers.geoapify import GeoapifyPlaces
    from agentflow.travel.providers.liteapi import LiteApiHotels
    from agentflow.travel.providers.openmeteo import OpenMeteoGeo, OpenMeteoWeather
    from agentflow.travel.providers.serpapi_flights import SerpApiFlights

    shared = client if client is not None else new_client()
    providers = TravelProviders(
        geo=OpenMeteoGeo(client=shared),
        weather=OpenMeteoWeather(client=shared),
        places=GeoapifyPlaces(client=shared),
        flight_search=SerpApiFlights(client=shared, db=db),
        flight_booking=DuffelFlights(client=shared),
        hotels=LiteApiHotels(client=shared),
    )
    # Not a dataclass field (base.py is not ours to change); it only exists so the
    # app can close the connection pool on shutdown.
    providers._shared_client = shared if client is None else None  # type: ignore[attr-defined]
    return providers


async def close_travel_providers(providers: TravelProviders) -> None:
    """Close the shared HTTP client created by `default_travel_providers`."""
    shared = getattr(providers, "_shared_client", None)
    if shared is not None:
        await shared.aclose()
        providers._shared_client = None  # type: ignore[attr-defined]
