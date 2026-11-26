"""Everything that talks to Flagsmith lives here.

Two flags drive the app:

* EXPERIMENT_FLAG (multivariate, e.g. ``search_layout``): its variants are the
  versions under test. Flagsmith Experimentation assigns each visitor and we
  record the exposure with ``track_exposure_event``.
* GUARDRAIL_FLAG (boolean, e.g. ``shipsafe_halt``): flipped on by the guardrail
  when a variant is unhealthy. Its value lists the halted variants as a comma
  separated string. Flagsmith locks the experiment flag while an experiment
  runs, so the guardrail uses this separate kill switch instead.

If Flagsmith cannot be reached, ``default_flag_handler`` makes every visitor get
the control version and the guardrail reads as "not halted", so the site keeps
working with the safe, known behaviour.
"""

import logging
from dataclasses import dataclass

from flagsmith import Flagsmith
from flagsmith.models import DefaultFlag

from .config import settings

log = logging.getLogger("shipsafe.flags")


def _defaults(feature_name: str) -> DefaultFlag:
    if feature_name == settings.experiment_flag:
        return DefaultFlag(enabled=True, value=settings.control_variant)
    return DefaultFlag(enabled=False, value=None)


@dataclass
class Assignment:
    layout: str  # the flag value we actually render
    variant_key: str  # Flagsmith's variant key for the identity (or the layout)
    in_experiment: bool
    halted: bool  # True when the assigned variant was halted and control was served
    source: str  # "flagsmith" or "fallback"


def _layout_and_key(flag) -> tuple[str, str]:
    layout = str(flag.value) if flag.value not in (None, "") else settings.control_variant
    key = str(getattr(flag, "variant", None) or layout)
    return layout, key


class FlagService:
    def __init__(self, client: Flagsmith | None = None):
        if client is not None:
            self.client = client
        elif settings.environment_key:
            self.client = Flagsmith(
                environment_key=settings.environment_key,
                api_url=settings.api_url,
                enable_events=True,
                default_flag_handler=_defaults,
                request_timeout_seconds=2,
            )
        else:
            log.warning("FLAGSMITH_ENVIRONMENT_KEY is not set: running in fallback mode")
            self.client = None

    def halted_variants(self, identifier: str, flags=None) -> set[str]:
        """Variant keys or layout values the guardrail has switched off."""
        if self.client is None:
            return set()
        flags = flags or self.client.get_identity_flags(identifier)
        flag = flags.get_flag(settings.guardrail_flag)
        if not flag.enabled or not flag.value:
            return set()
        return {v.strip() for v in str(flag.value).split(",") if v.strip()}

    def assign(self, identifier: str) -> Assignment:
        """One Flagsmith request per visit: evaluate both flags, then decide.

        This mirrors ``get_experiment_flag`` (which would make a second request)
        but lets us skip the exposure when the guardrail has halted the variant,
        so halted visitors never pollute the experiment's data.
        """
        control = settings.control_variant
        if self.client is None:
            return Assignment(control, control, False, False, "fallback")

        flags = self.client.get_identity_flags(identifier)
        flag = flags.get_flag(settings.experiment_flag)
        source = "fallback" if isinstance(flag, DefaultFlag) else "flagsmith"
        layout, key = _layout_and_key(flag)

        if self.halted_variants(identifier, flags) & {layout, key} and layout != control:
            return Assignment(control, key, False, True, source)

        exp = getattr(flag, "experiment", None)
        in_exp = bool(source == "flagsmith" and flag.enabled and exp and exp.in_experiment)
        if in_exp and getattr(flag, "variant", None):
            self.client.track_exposure_event(
                settings.experiment_flag,
                identifier=identifier,
                value=flag.variant,
                metadata={"experiment_id": exp.id},
            )
        return Assignment(layout, key, in_exp, False, source)

    def track_conversion(self, identifier: str, value: float | None = None) -> None:
        if self.client is None:
            return
        self.client.track_event(settings.conversion_event, identifier=identifier, value=value)

    def close(self) -> None:
        if self.client is not None:
            self.client.close()
