"""Personal Tesla app credentials managed by Home Assistant."""
from homeassistant.components.application_credentials import AuthImplementation, AuthorizationServer

BASE = "https://fleet-auth.prd.vn.cloud.tesla.com/oauth2/v3/"
TOKEN = BASE + "token"


class TeslaAuth(AuthImplementation):
    @property
    def extra_authorize_data(self):
        return {
            "prompt": "login",
            "prompt_missing_scopes": "true",
            "scope": "openid offline_access energy_device_data energy_cmds",
        }


async def async_get_auth_implementation(hass, auth_domain, credential):
    return TeslaAuth(
        hass, auth_domain, credential, AuthorizationServer(BASE + "authorize", TOKEN)
    )
