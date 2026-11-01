# SPDX-License-Identifier: MIT
"""Pure display formatting for Blender-side connection diagnostics."""

_HOST_TRANSPORT_LABELS = {
    "stdio": "stdio",
    "streamable_http": "Streamable HTTP",
}


def connection_diagnostic_labels(bridge_running, host_connected=None, host_transport=None):
    """Format independent bridge and MCP-host states without probing either endpoint."""
    if host_connected is True:
        host_state = "Connected"
    elif host_connected is False:
        host_state = "Disconnected"
    else:
        host_state = "Unknown"

    if isinstance(host_transport, str):
        normalized_transport = host_transport.strip().casefold().replace("-", "_").replace(" ", "_")
    else:
        normalized_transport = ""

    return {
        "bridge_state": "Running" if bridge_running else "Stopped",
        "host_state": host_state,
        "host_transport": _HOST_TRANSPORT_LABELS.get(normalized_transport, "Unknown"),
    }
