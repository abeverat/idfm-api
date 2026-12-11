from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum, unique
from functools import total_ordering
from typing import Optional
from zoneinfo import ZoneInfo

from idfm_api.utils import strip_html

SIRI_DATETIME_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"


def _siri_time_text(value) -> Optional[str]:
    """Return a SIRI time value stripped of whitespace, or None if it is
    missing: null, not a string, empty or made only of whitespace."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text or None


def _parse_optional_siri_datetime(value) -> Optional[datetime]:
    """Parse a SIRI datetime as UTC, or return None if it is missing."""
    if _siri_time_text(value) is None:
        return None
    return _parse_siri_datetime(value)


def _parse_siri_datetime(value) -> datetime:
    """Parse a SIRI datetime as UTC.

    Historically PRIM always sent UTC timestamps suffixed with ``Z``
    (``2026-12-02T21:29:57.000Z``). Since December 2026 the stop-monitoring
    feed also returns ISO-8601 datetimes with a UTC offset
    (``2026-12-02T22:29:57.000+01:00``), which makes the hardcoded
    ``%Y-%m-%dT%H:%M:%S.%fZ`` format raise a ValueError and kills the
    whole update. Both forms are accepted here and normalised to UTC so
    callers keep getting a timezone-aware datetime in UTC. A datetime
    without any offset is assumed to already be in UTC.
    """
    text = _siri_time_text(value)
    if text is None:
        raise ValueError("missing SIRI datetime value")

    if text.endswith("Z"):
        text = text[:-1] + "+00:00"

    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        # Fall back to the historical format for exotic inputs.
        parsed = datetime.strptime(text, SIRI_DATETIME_FORMAT)

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)

    return parsed.astimezone(timezone.utc)


@unique
class TransportType(str, Enum):
    """
    Represents the type of transport
    """

    METRO = "metro"
    TRAM = "tram"
    TRAIN = "rail"
    BUS = "bus"


@unique
class TransportStatus(str, Enum):
    """
    Represents the status of a transport
    """

    ON_TIME = "onTime"
    MISSED = "missed"
    ARRIVED = "arrived"
    NOT_EXPECTED = "notExpected"
    DELAYED = "delayed"
    EARLY = "early"
    CANCELLED = "cancelled"
    NO_REPORT = "noReport"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class LineData:
    """
    Represents a line of a transport
    """

    name: str
    id: str
    type: TransportType


@dataclass(frozen=True)
class StopData:
    """
    Represents a stop area of a line
    """

    name: str
    stop_id: str
    x: float
    y: float
    zip_code: str
    city: str
    exchange_area_id: str
    exchange_area_name: str

    @staticmethod
    def from_json(data: dict):
        return StopData(
            name=data.get("name"),
            stop_id=data.get("stop_id"),
            x=data.get("x"),
            y=data.get("y"),
            zip_code=data.get("zipCode"),
            city=data.get("city"),
            exchange_area_id=data.get("exchange_area_id"),
            exchange_area_name=data.get("exchange_area_name"),
        )


@dataclass(frozen=True)
class InfoData:
    """
    Represents a traffic information fragment
    """

    id: str
    name: str
    message: str
    start_time: Optional[datetime]
    end_time: Optional[datetime]
    severity: int
    type: str

    @staticmethod
    def from_json(data: dict):
        name = ""
        message = ""
        if "Message" in data["Content"]:
            for i in data["Content"]["Message"]:
                if "MessageType" in i:
                    if i["MessageType"] == "TEXT_ONLY":
                        message = i["MessageText"]["value"]
                    if i["MessageType"] == "SHORT_MESSAGE":
                        name = i["MessageText"]["value"]

        return InfoData(
            name=name,
            id=data.get("id"),
            message=message,
            # Either time may be missing, empty or null: keep the message and
            # leave the time as None rather than failing the whole line.
            start_time=_parse_optional_siri_datetime(data.get("RecordedAtTime")),
            end_time=_parse_optional_siri_datetime(data.get("ValidUntilTime")),
            type=data["InfoChannelRef"]["value"],
            severity=data.get("InfoMessageVersion"),
        )


@dataclass(frozen=True)
class ReportData:
    """
    Represents a traffic information fragment (navitia version)
    """

    id: str
    name: str
    message: str
    periods: list[(datetime, datetime)]
    severity: int
    effect: str
    category: str
    cause: str
    type: str

    @staticmethod
    def from_json(data: dict):
        name = ""
        message = ""
        if "messages" in data:
            for i in data["messages"]:
                if i["channel"]["name"] == "titre":
                    name = i["text"]
                elif i["channel"]["name"] == "moteur":
                    message = strip_html(i["text"])

        periods = []
        for i in data["application_periods"]:
            periods.append(
                (
                    datetime.strptime(i["begin"], "%Y%m%dT%H%M%S").replace(
                        tzinfo=ZoneInfo("Europe/Paris")
                    ),
                    datetime.strptime(i["end"], "%Y%m%dT%H%M%S").replace(
                        tzinfo=ZoneInfo("Europe/Paris")
                    ),
                )
            )

        return ReportData(
            name=name,
            id=data.get("id"),
            message=message,
            periods=periods,
            category=data.get("category"),
            cause=data.get("cause"),
            severity=data["severity"]["priority"],
            effect=data["severity"]["effect"],
            type=data["severity"]["name"],
        )


@dataclass(frozen=True)
@total_ordering
class TrafficData:
    """
    Represents a schedule for a specific path
    """

    line_id: str
    note: str
    destination_name: str
    destination_id: str
    direction: str
    schedule: datetime
    retarted: bool
    at_stop: bool
    platform: str
    status: str

    @staticmethod
    def from_json(data: dict):
        try:
            dir = data["MonitoredVehicleJourney"]["DirectionName"][0]["value"]
        except (KeyError, IndexError):
            dir = data["MonitoredVehicleJourney"]["DestinationName"][0]["value"]

        try:
            note = data["MonitoredVehicleJourney"]["JourneyNote"][0]["value"]
        except (KeyError, IndexError):
            note = ""

        # Since December 2026 PRIM may send one of these times as an empty
        # string: treat it (or a blank or null one) as missing and use the
        # other one, or skip the visit, rather than failing the whole stop.
        call = data["MonitoredVehicleJourney"]["MonitoredCall"]
        expected_time = _siri_time_text(
            call.get("ExpectedArrivalTime")
        ) or _siri_time_text(call.get("ExpectedDepartureTime"))
        if expected_time is None:
            return None
        sch = _parse_siri_datetime(expected_time)

        try:
            atstop = data["MonitoredVehicleJourney"]["MonitoredCall"]["VehicleAtStop"]
        except KeyError:
            atstop = None

        try:
            plat = data["MonitoredVehicleJourney"]["MonitoredCall"][
                "ArrivalPlatformName"
            ]["value"]
        except KeyError:
            plat = ""

        if (
            "ArrivalStatus" in data["MonitoredVehicleJourney"]["MonitoredCall"]
            and data["MonitoredVehicleJourney"]["MonitoredCall"]["ArrivalStatus"] != ""
        ):
            status = TransportStatus(
                data["MonitoredVehicleJourney"]["MonitoredCall"]["ArrivalStatus"]
            )
        elif (
            "DepartureStatus" in data["MonitoredVehicleJourney"]["MonitoredCall"]
            and data["MonitoredVehicleJourney"]["MonitoredCall"]["DepartureStatus"]
            != ""
        ):
            status = TransportStatus(
                data["MonitoredVehicleJourney"]["MonitoredCall"]["DepartureStatus"]
            )
        else:
            status = TransportStatus.UNKNOWN

        return TrafficData(
            line_id=data["MonitoredVehicleJourney"]["LineRef"]["value"],
            note=note,
            destination_name=data["MonitoredVehicleJourney"]["DestinationName"][0][
                "value"
            ],
            destination_id=data["MonitoredVehicleJourney"]["DestinationRef"]["value"],
            direction=dir,
            schedule=sch,
            retarted=status
            not in [
                TransportStatus.ON_TIME,
                TransportStatus.ARRIVED,
                TransportStatus.UNKNOWN,
            ],
            at_stop=atstop,
            platform=plat,
            status=status,
        )

    def __eq__(self, other):
        if type(other) is TrafficData:
            return (
                self.schedule == other.schedule
                and self.line_id == other.line_id
                and self.destination_id == other.destination_id
            )
        else:
            return False

    def __lt__(self, other):
        if type(other) is datetime:
            return self.schedule < other
        elif type(other) is TrafficData:
            return (
                (self.schedule is None or other.schedule is None)
                or self.schedule < other.schedule
            ) or (
                (self.destination_name is None or other.destination_name is None)
                or self.destination_name < other.destination_name
            )
        else:
            return NotImplemented
