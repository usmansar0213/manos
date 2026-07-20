from typing import Any
from datetime import datetime, timedelta

from ...calendar_client import CalendarIntegrationError, calendar_settings_status, create_event, list_events_between, update_event
from ..base import Skill, SkillExecutionError, SkillMetadata


class CalendarSkill(Skill):
    metadata = SkillMetadata(
        id="calendar",
        name="Calendar Skill",
        capability="Scheduling",
        department="operations",
        description="Membaca jadwal Google Calendar, serta membuat/mengubah event setelah approval.",
        actions=("create_calendar_event", "update_calendar_event"),
    )

    def status(self) -> dict[str, Any]:
        details = calendar_settings_status()
        configured = bool(details.get("token_present") and details.get("credentials_present"))
        return {
            **self.metadata.__dict__,
            "configured": configured,
            "connected": configured,
            "details": details,
        }

    def execute_approved(self, action_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        if action_type == "create_calendar_event":
            return self._create(payload)
        if action_type == "update_calendar_event":
            return self._update(payload)
        raise SkillExecutionError(f"Calendar Skill tidak mendukung action {action_type}.")

    def _create(self, payload: dict[str, Any]) -> dict[str, Any]:
        events = payload.get("events")
        if isinstance(events, list) and events:
            created_events = []
            skipped_events = []
            for event_payload in events:
                if self._event_exists(event_payload):
                    skipped_events.append(event_payload)
                    continue
                try:
                    created_events.append(
                        create_event(
                            summary=event_payload.get("summary") or "",
                            start=event_payload.get("start") or "",
                            end=event_payload.get("end") or "",
                            description=event_payload.get("description"),
                            location=event_payload.get("location"),
                            calendar_id=event_payload.get("calendarId") or payload.get("calendarId") or "primary",
                            timezone=event_payload.get("timezone") or payload.get("timezone") or "Asia/Jakarta",
                        )
                    )
                except CalendarIntegrationError as exc:
                    raise SkillExecutionError(str(exc)) from exc

            return {
                "ok": True,
                "skillId": self.metadata.id,
                "actionType": "create_calendar_event",
                "resultText": f"{len(created_events)} events were created in the calendar." + (f" {len(skipped_events)} events were skipped because they already exist." if skipped_events else ""),
                "events": created_events,
                "skippedEvents": skipped_events,
            }

        try:
            created = create_event(
                summary=payload.get("summary") or "",
                start=payload.get("start") or "",
                end=payload.get("end") or "",
                description=payload.get("description"),
                location=payload.get("location"),
                calendar_id=payload.get("calendarId") or "primary",
                timezone=payload.get("timezone") or "Asia/Jakarta",
            )
        except CalendarIntegrationError as exc:
            raise SkillExecutionError(str(exc)) from exc

        return {
            "ok": True,
            "skillId": self.metadata.id,
            "actionType": "create_calendar_event",
            "resultText": f"Event \"{created['summary']}\" was created in the calendar ({created['start']}).",
            "event": created,
        }

    def _event_exists(self, payload: dict[str, Any]) -> bool:
        summary = (payload.get("summary") or "").strip()
        start = payload.get("start") or ""
        if not summary or not start:
            return False
        try:
            start_dt = datetime.fromisoformat(start)
            events = list_events_between(start_dt - timedelta(minutes=1), start_dt + timedelta(minutes=1), max_results=10)
        except (CalendarIntegrationError, ValueError):
            return False
        return any((event.get("summary") or "").strip() == summary and event.get("start") == start for event in events)

    def _update(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            updated = update_event(
                event_id=payload.get("eventId") or "",
                summary=payload.get("summary"),
                start=payload.get("start"),
                end=payload.get("end"),
                description=payload.get("description"),
                location=payload.get("location"),
                calendar_id=payload.get("calendarId") or "primary",
                timezone=payload.get("timezone") or "Asia/Jakarta",
            )
        except CalendarIntegrationError as exc:
            raise SkillExecutionError(str(exc)) from exc

        return {
            "ok": True,
            "skillId": self.metadata.id,
            "actionType": "update_calendar_event",
            "resultText": f"Event \"{updated['summary']}\" was updated ({updated['start']}).",
            "event": updated,
        }
