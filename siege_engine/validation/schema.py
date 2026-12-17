"""JSON Schema for the three external inputs. Cross-file checks live in Python."""
from .protocol import ACTIONS, ATTEST, DIFFICULTY, OUTCOMES, VERSION, WINDOW_MS


def _object(**fields):
    return dict(type="object", required=list(fields), properties=fields, additionalProperties=False)


def _array(items, **settings):
    return dict(type="array", items=items, **settings)


def _optional(value):
    return dict(anyOf=[value, dict(type="null")])


def _select(values):
    return dict(enum=list(values))


def schemas():
    ident = dict(type="integer", minimum=1)
    token = dict(type="string", minLength=1, maxLength=128)
    sha = dict(type="string", pattern="^[a-f0-9]{64}$")
    at = dict(type="integer", minimum=0)
    interval = _array(at, minItems=2, maxItems=2)
    moment = dict(type="string", format="date-time")
    confirmed = dict(const=True)
    grade = _optional(dict(type="number", minimum=1, maximum=10))
    version = dict(const=VERSION)
    common = dict(version=version, trained_until_utc=moment)
    source = dict(match_id=ident, source_key=token, channel=token, channel_id=token)
    plan = _object(**common, start_utc=moment, stop_utc=moment, algorithm=token,
                   complete_inventory=confirmed, sources_verified=confirmed,
                   tactical_sha=_optional(sha), vpg_only_sha=_optional(sha),
                   club_ids=_array(_object(team_slug=token, vpg_team_id=ident)),
                   development=_array(_object(**source, source_sha=_optional(sha)), minItems=1),
                   views=_array(_object(**source, source_type=_select(("local_file", "twitch_vod")),
                                        source_sha=_optional(sha), camera=token,
                                        halves_ms=_array(interval, minItems=2, maxItems=2),
                                        stress_ms=_array(_object(at_ms=at, reason=token)))),
                   unavailable=_array(_object(match_id=ident, reason=token)))
    forecast = _object(**common, tactical_sha=sha, vpg_only_sha=sha, blind_to_test_labels=confirmed,
                       vpg_inputs_only_for_baseline=confirmed,
                       rows=_array(_object(match_id=ident, vpg_user_id=ident, role=token,
                                           tactical=grade, vpg_only=grade)))
    event = _object(at_ms=dict(**at, maximum=WINDOW_MS - 1), action=_select(ACTIONS),
                    team=_select(("A", "B", None)), actor=_optional(token),
                    outcome=_select(OUTCOMES), difficulty=_select(DIFFICULTY))
    response = _object(version=version, packet_sha=sha, reviewer=token,
                       attestations=_object(**{field: confirmed for field in ATTEST}),
                       windows=_array(_object(id=token, surveyed=confirmed, hidden_ms=_array(interval),
                                              events=_array(event))),
                       ratings=_array(_object(id=token, surveyed=confirmed, grade=grade,
                                              unavailable_reason=dict(type="string", maxLength=128))))
    return {k: {"$schema": "https://json-schema.org/draft/2020-12/schema", **spec}
            for k, spec in dict(plan=plan, forecasts=forecast, response=response).items()}
