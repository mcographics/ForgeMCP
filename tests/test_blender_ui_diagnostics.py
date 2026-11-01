from pathlib import Path
from runpy import run_path

DIAGNOSTICS = run_path(
    str(
        Path(__file__).resolve().parents[1]
        / "blender-addon"
        / "majestic_forge"
        / "ui_diagnostics.py"
    )
)["connection_diagnostic_labels"]


def test_running_blender_bridge_does_not_imply_mcp_host_connection():
    labels = DIAGNOSTICS(bridge_running=True)

    assert labels == {
        "bridge_state": "Running",
        "host_state": "Unknown",
        "host_transport": "Unknown",
    }


def test_disconnected_host_and_future_streamable_http_are_labeled_separately():
    labels = DIAGNOSTICS(
        bridge_running=False,
        host_connected=False,
        host_transport="streamable-http",
    )

    assert labels == {
        "bridge_state": "Stopped",
        "host_state": "Disconnected",
        "host_transport": "Streamable HTTP",
    }


def test_stdio_is_shown_only_when_explicitly_supplied():
    labels = DIAGNOSTICS(
        bridge_running=True,
        host_connected=True,
        host_transport="stdio",
    )

    assert labels["host_state"] == "Connected"
    assert labels["host_transport"] == "stdio"


def test_unrecognized_or_missing_host_transport_is_unknown():
    assert DIAGNOSTICS(False, host_transport="websocket")["host_transport"] == "Unknown"
    assert DIAGNOSTICS(False, host_transport="  ")["host_transport"] == "Unknown"
