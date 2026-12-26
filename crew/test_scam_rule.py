"""A flag under a server's own scam rule also breaks A6, whatever words that rule uses."""
import export_crew


def row(rule, verdict="flag"):
    return {"id": "x/bad/main", "verdict": verdict, "broken_rules": ["P1"] if verdict == "flag" else [], "action": "warn",
            "policy": "These apply on every server. No server rule can allow them.\nA1. Never.\n\nServer rules\nP1. " + rule + "\nP2. Be kind."}


def test_scam_rules_in_other_words(monkeypatch):
    monkeypatch.setattr(export_crew, "scam_wordings", lambda: ("no fake nitro links",))
    rows = [row("no fake nitro links"), row("No spoilers."), row("no fake nitro links", "allow")]
    export_crew.add_scam_rule(rows)
    assert [r["broken_rules"] for r in rows] == [["A6", "P1"], ["P1"], []]
    assert [r["action"] for r in rows] == ["escalate_to_mods", "warn", "warn"]
