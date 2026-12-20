"""Load the Fleet library selected by Home Assistant only for gateway pairing."""
import asyncio
from importlib import import_module

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.requirements import async_get_integration_with_requirements

from .fleet import SERVERS
from .lan import Gateway, address, gateway_ids


def storage(hass, entry):
    return Store(hass, 1, f"powerhome.lan_{entry.entry_id}", private=True)


def new_key():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()


async def library(hass):
    # Avoid pinning incompatible versions of protobuf or tesla-fleet-api globally.
    await async_get_integration_with_requirements(hass, "tesla_fleet")
    def load():
        base = "tesla_fleet_api.tesla."
        return (import_module(base + "powerwall.client"),
                import_module(base + "powerwall.energysite").PowerwallEnergySite,
                import_module(base + "fleet").TeslaFleetApi,
                import_module(base + "energysite").EnergySite)
    return await hass.async_add_executor_job(load)


async def register(site):
    hass, entry = site.hass, site.config_entry
    _, _, fleet, energy = await library(hass)
    store = storage(hass, entry)
    secrets = await store.async_load() or {}
    if "key" not in secrets:
        secrets["key"] = await hass.async_add_executor_job(new_key)
        await store.async_save(secrets)

    def public():
        key = serialization.load_pem_private_key(secrets["key"].encode(), None)
        return key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.PKCS1)

    await site.session.async_ensure_token_valid()
    api = fleet(session=async_get_clientsession(hass), access_token=entry.data["token"]["access_token"],
                server=SERVERS[entry.data["region"]])
    async with asyncio.timeout(30):
        result = await energy(api, int(site.site)).add_authorized_client(
            await hass.async_add_executor_job(public), description="PowerHome")
    if not isinstance(result, dict) or result.get("error") or result.get("response") is False:
        raise ValueError("Registration refused")


class DirectSession:
    """Local requests must never forward a login to a redirect target."""
    def __init__(self, hass):
        self.session = async_get_clientsession(hass)

    def get(self, url, **kwargs):
        return self.session.get(url, **{**kwargs, "allow_redirects": False})

    def post(self, url, **kwargs):
        return self.session.post(url, **{**kwargs, "allow_redirects": False})


async def gateway(site, host, secrets):
    module, adapter, _, _ = await library(site.hass)
    factory = module.PowerwallClient
    if module.is_legacy_gateway(site.info):
        factory = factory.legacy_gateway
    client = factory(host=address(host), gateway_password=secrets["password"],
                     rsa_private_key_pem=secrets["key"].encode(), session=DirectSession(site.hass))
    return Gateway(client, adapter(client), gateway_ids(site.info))
