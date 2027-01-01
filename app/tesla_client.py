from copy import copy

import teslapy


class AuthFailed(Exception):
    pass


def refuse_interactive_login(_url):
    raise AuthFailed()


def session(config, db, *, interactive=False):
    def load():
        cache = db.load_cache()
        if interactive:
            # Permit a fresh login even when the cached authorization was revoked.
            cache.pop(config.email, None)
        return cache

    return teslapy.Tesla(
        config.email, cache_loader=load, cache_dumper=db.dump_cache,
        authenticator=refuse_interactive_login,
        retry=teslapy.Retry(total=2, status_forcelist=(500, 502, 503, 504)),
        timeout=20,
    )


def select_vehicle(tesla, vin):
    if not tesla.authorized:
        raise AuthFailed()
    for vehicle in tesla.vehicle_list():
        if not vin or vehicle["vin"] == vin:
            return vehicle
    raise LookupError("No matching vehicle")


def read_data(vehicle):
    # TeslaPy merges responses into the vehicle dict. Keep previous summary
    # fields and stale telemetry out of the stored response.
    fresh = copy(vehicle)
    fresh.clear()
    fresh["id_s"] = vehicle["id_s"]
    return dict(fresh.get_vehicle_data())
