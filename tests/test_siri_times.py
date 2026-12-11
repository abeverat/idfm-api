import pytest

from idfm_api.models import InfoData, TrafficData


def _payload(**call_times):
    return {
        "MonitoredVehicleJourney": {
            "DirectionName": [{"value": "Retour"}],
            "DestinationName": [{"value": "Paris Montparnasse"}],
            "DestinationRef": {"value": "destination"},
            "LineRef": {"value": "C01103"},
            "MonitoredCall": {"ArrivalStatus": "onTime", **call_times},
        }
    }


def test_utc_time_is_parsed():
    traffic = TrafficData.from_json(
        _payload(ExpectedArrivalTime="2026-12-02T13:07:19.000Z")
    )

    assert traffic.schedule.isoformat() == "2026-12-02T13:07:19+00:00"


def test_time_with_offset_is_converted_to_utc():
    traffic = TrafficData.from_json(
        _payload(ExpectedArrivalTime="2026-12-02T14:07:19.000+01:00")
    )

    assert traffic.schedule.isoformat() == "2026-12-02T13:07:19+00:00"


def test_empty_arrival_time_falls_back_to_departure_time():
    traffic = TrafficData.from_json(
        _payload(
            ExpectedArrivalTime="",
            ExpectedDepartureTime="2026-12-02T14:07:19.000+01:00",
        )
    )

    assert traffic.schedule.isoformat() == "2026-12-02T13:07:19+00:00"


def test_visit_without_any_time_is_skipped():
    assert TrafficData.from_json(_payload(ExpectedArrivalTime="")) is None
    assert (
        TrafficData.from_json(
            _payload(ExpectedArrivalTime="", ExpectedDepartureTime="")
        )
        is None
    )
    assert TrafficData.from_json(_payload()) is None


def test_naive_time_is_assumed_utc():
    traffic = TrafficData.from_json(
        _payload(ExpectedArrivalTime="2026-12-02T13:07:19.000")
    )

    assert traffic.schedule.isoformat() == "2026-12-02T13:07:19+00:00"


def test_time_surrounded_by_whitespace_is_parsed():
    traffic = TrafficData.from_json(
        _payload(ExpectedArrivalTime=" 2026-12-02T14:07:19.000+01:00 ")
    )

    assert traffic.schedule.isoformat() == "2026-12-02T13:07:19+00:00"


@pytest.mark.parametrize("missing", ["", " ", "\t\n", None])
def test_blank_or_null_arrival_time_falls_back_to_departure_time(missing):
    traffic = TrafficData.from_json(
        _payload(
            ExpectedArrivalTime=missing,
            ExpectedDepartureTime="2026-12-02T14:07:19.000+01:00",
        )
    )

    assert traffic.schedule.isoformat() == "2026-12-02T13:07:19+00:00"


@pytest.mark.parametrize("missing", ["", " ", None])
def test_visit_with_only_blank_or_null_times_is_skipped(missing):
    assert (
        TrafficData.from_json(
            _payload(ExpectedArrivalTime=missing, ExpectedDepartureTime=missing)
        )
        is None
    )


def _info_payload(**times):
    return {
        "id": "message-1",
        "Content": {
            "Message": [
                {
                    "MessageType": "SHORT_MESSAGE",
                    "MessageText": {"value": "Trafic perturbé"},
                },
                {
                    "MessageType": "TEXT_ONLY",
                    "MessageText": {"value": "Travaux sur la ligne"},
                },
            ]
        },
        "InfoChannelRef": {"value": "Perturbation"},
        "InfoMessageVersion": 1,
        **times,
    }


def test_info_times_with_offset_are_converted_to_utc():
    info = InfoData.from_json(
        _info_payload(
            RecordedAtTime="2026-12-02T14:07:19.000+01:00",
            ValidUntilTime="2026-12-03T02:00:00.000+01:00",
        )
    )

    assert info.start_time.isoformat() == "2026-12-02T13:07:19+00:00"
    assert info.end_time.isoformat() == "2026-12-03T01:00:00+00:00"
    assert info.name == "Trafic perturbé"
    assert info.message == "Travaux sur la ligne"


def test_info_utc_times_are_parsed():
    info = InfoData.from_json(
        _info_payload(
            RecordedAtTime="2026-12-02T13:07:19.000Z",
            ValidUntilTime="2026-12-03T01:00:00.000Z",
        )
    )

    assert info.start_time.isoformat() == "2026-12-02T13:07:19+00:00"
    assert info.end_time.isoformat() == "2026-12-03T01:00:00+00:00"


@pytest.mark.parametrize("missing", ["", " ", None])
def test_info_blank_or_null_times_are_none(missing):
    info = InfoData.from_json(
        _info_payload(RecordedAtTime=missing, ValidUntilTime=missing)
    )

    assert info.start_time is None
    assert info.end_time is None
    assert info.message == "Travaux sur la ligne"


def test_info_without_times_keeps_message():
    info = InfoData.from_json(_info_payload())

    assert info.start_time is None
    assert info.end_time is None
    assert info.name == "Trafic perturbé"
