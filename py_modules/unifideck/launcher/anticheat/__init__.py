"""launcher/anticheat — Easy Anti-Cheat support shared by every store.

* :mod:`.host` reads whether this machine meets Easy Anti-Cheat Linux v2's
  requirements (Secure Boot, kernel lockdown, TPM 2.0, IOMMU, not SteamOS).
* :mod:`.runtime` finds Steam's Proton EasyAntiCheat Runtime and points a
  game's Proton at it.
* :mod:`.games` lists the games that need the v2 host checks.

Stdlib only, Python 3.10 safe: the launcher (system Python) and the plugin
backend (Decky's Python) both import it.
"""
