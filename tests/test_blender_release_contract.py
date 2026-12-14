from pathlib import Path

ADDON_SOURCE = Path(__file__).resolve().parents[1] / "blender-addon" / "majestic_forge" / "__init__.py"
TRANSFER_SOURCE = Path(__file__).resolve().parents[1] / "blender-addon" / "majestic_forge" / "transfer_ui.py"


def test_blender_release_advertises_compatible_protocol_and_bidirectional_transfer():
    source = ADDON_SOURCE.read_text(encoding="utf-8")

    assert '"version": (0, 2, 51)' in source
    assert 'ADDON_VERSION = "0.2.51-alpha.2"' in source
    assert "BRIDGE_PROTOCOL_VERSION = 1" in source
    assert "TRANSFER_CONTRACT_VERSION = 1" in source
    assert '"bridge_protocol_version": BRIDGE_PROTOCOL_VERSION' in source
    assert '"transfer_contract_version": TRANSFER_CONTRACT_VERSION' in source
    for capability in ("export_preview", "export_apply", "import_preview", "import_apply"):
        assert f'"{capability}"' in source
    for capability in (
        "geometry_node_groups", "geometry_node_group_info", "geometry_nodes_preview",
        "geometry_nodes_apply", "character_info",
    ):
        assert f'"{capability}"' in source
    assert 'text="Connection Diagnostics"' in source
    assert '"Adapter: Authenticated local TCP"' in source
    assert "connection_diagnostic_labels" in source
    assert 'bl_label = "Advanced Diagnostics"' in source
    assert 'bl_label = "LiveMotion"' in source
    assert 'bl_label = "Settings"' in source
    assert 'scale=10.0)' in source
    assert '"Last auth request:' in source
    reload_order = source.split("MODULE_RELOAD_ORDER = (", 1)[1].split(")", 1)[0]
    positions = {name: reload_order.index(f'"{name}"') for name in (
        "geometry_capacity", "automation", "rigging", "autorigpro", "arp_reference", "creative",
    )}
    assert positions["geometry_capacity"] < positions["automation"] < positions["rigging"]
    assert positions["rigging"] < positions["arp_reference"] < positions["creative"]
    assert positions["autorigpro"] < positions["arp_reference"]
    transfer = TRANSFER_SOURCE.read_text(encoding="utf-8")
    assert 'bl_label = "Send to Unreal"' in transfer
