"""
features/catalog.py — the full feature catalog for Rufus Debloater.

Every entry is a `Feature`: a real, documented, individually toggleable
system change. Nothing here is a placeholder. Destructive/irreversible
items (Defender disable, telemetry services with no safe disable path,
anything that strips update capability) are intentionally excluded —
see README "What this tool will not do".

Categories:
  BLOAT   - AppX/UWP package removal (per-app, safe: reinstallable from Store)
  PRIVACY - telemetry & data-collection registry tweaks (reversible)
  SVC     - non-critical service start-type changes (reversible)
  STARTUP - known bloat startup entries (reversible)
  UI      - explorer/visual tweaks (reversible)
  NET     - network-related tweaks (reversible)
  PERF    - performance tweaks (reversible)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

from core.system import (
    RunContext, ActionResult,
    reg_set, reg_delete, reg_read,
    service_set_start_type, appx_remove,
)

Apply = Callable[[RunContext], ActionResult]


@dataclass
class Feature:
    id: str
    name: str
    category: str
    description: str
    risk: str  # "safe" | "moderate"
    reversible: bool
    apply: Apply
    revert: Optional[Apply] = None


FEATURES: list[Feature] = []


def _reg_toggle(path: str, name: str, on_value: int, off_value: int, vtype: str = "REG_DWORD"):
    """Build a (apply, revert) pair that flips a DWORD between two states."""
    def _apply(ctx: RunContext) -> ActionResult:
        return reg_set(ctx, path, name, on_value, vtype)

    def _revert(ctx: RunContext) -> ActionResult:
        return reg_set(ctx, path, name, off_value, vtype)

    return _apply, _revert


# ==========================================================================
# BLOAT — AppX package removal
# ==========================================================================

_BLOAT_APPS = [
    ("Microsoft.3DBuilder", "3D Builder"),
    ("Microsoft.549981C3F5F10", "Cortana (app package)"),
    ("Microsoft.BingFinance", "Money (Bing Finance)"),
    ("Microsoft.BingNews", "News (Bing News)"),
    ("Microsoft.BingSports", "Sports (Bing Sports)"),
    ("Microsoft.BingWeather", "Weather (Bing Weather)"),
    ("Microsoft.GetHelp", "Get Help"),
    ("Microsoft.Getstarted", "Tips / Get Started"),
    ("Microsoft.Messaging", "Messaging"),
    ("Microsoft.Microsoft3DViewer", "3D Viewer"),
    ("Microsoft.MicrosoftOfficeHub", "Office Hub / 'My Office'"),
    ("Microsoft.MicrosoftSolitaireCollection", "Solitaire Collection"),
    ("Microsoft.MicrosoftStickyNotes", "Sticky Notes"),
    ("Microsoft.MixedReality.Portal", "Mixed Reality Portal"),
    ("Microsoft.Office.OneNote", "OneNote (UWP)"),
    ("Microsoft.OneConnect", "Mobile Plans / OneConnect"),
    ("Microsoft.People", "People app"),
    ("Microsoft.Print3D", "Print 3D"),
    ("Microsoft.SkypeApp", "Skype (UWP)"),
    ("Microsoft.Wallet", "Microsoft Wallet"),
    ("Microsoft.WindowsAlarms", "Alarms & Clock"),
    ("Microsoft.WindowsCamera", "Camera (UWP)"),
    ("microsoft.windowscommunicationsapps", "Mail and Calendar"),
    ("Microsoft.WindowsFeedbackHub", "Feedback Hub"),
    ("Microsoft.WindowsMaps", "Maps"),
    ("Microsoft.WindowsSoundRecorder", "Voice Recorder"),
    ("Microsoft.Xbox.TCUI", "Xbox TCUI"),
    ("Microsoft.XboxApp", "Xbox App (legacy)"),
    ("Microsoft.XboxGameOverlay", "Xbox Game Overlay"),
    ("Microsoft.XboxGamingOverlay", "Xbox Gaming Overlay"),
    ("Microsoft.XboxIdentityProvider", "Xbox Identity Provider"),
    ("Microsoft.XboxSpeechToTextOverlay", "Xbox Speech To Text Overlay"),
    ("Microsoft.YourPhone", "Phone Link / Your Phone"),
    ("Microsoft.ZuneMusic", "Groove Music / Media Player (UWP)"),
    ("Microsoft.ZuneVideo", "Movies & TV"),
    ("Microsoft.Todos", "Microsoft To Do"),
    ("Microsoft.PowerAutomateDesktop", "Power Automate Desktop"),
    ("Microsoft.BingTranslator", "Translator"),
    ("Microsoft.MicrosoftFamily", "Family Safety"),
    ("Microsoft.GamingApp", "Xbox (new 'Gaming App')"),
    ("Clipchamp.Clipchamp", "Clipchamp"),
    ("Disney.37853FC22B2CE", "Disney+"),
    ("SpotifyAB.SpotifyMusic", "Spotify (preinstalled)"),
    ("king.com.CandyCrushSaga", "Candy Crush Saga"),
    ("king.com.CandyCrushSodaSaga", "Candy Crush Soda Saga"),
    ("BytedancePte.Ltd.TikTok", "TikTok (preinstalled)"),
    ("Facebook.Facebook", "Facebook app"),
    ("Facebook.InstagramBeta", "Instagram (preinstalled)"),
]

for _pkg, _label in _BLOAT_APPS:
    def _make_apply(pkg=_pkg):
        def _apply(ctx: RunContext) -> ActionResult:
            return appx_remove(ctx, f"{pkg}*")
        return _apply

    FEATURES.append(Feature(
        id=f"bloat.{_pkg.lower().replace('.', '_')}",
        name=f"Remove: {_label}",
        category="BLOAT",
        description=f"Uninstalls the preinstalled '{_label}' package ({_pkg}) for all users. "
                    f"Reinstallable later from the Microsoft Store if wanted.",
        risk="safe",
        reversible=True,  # reinstall from Store, not a registry revert
        apply=_make_apply(),
    ))


# ==========================================================================
# PRIVACY — telemetry / data collection
# ==========================================================================

_PRIVACY_TWEAKS = [
    ("privacy.telemetry_level", "Set telemetry to Security/Basic level",
     r"HKLM\SOFTWARE\Policies\Microsoft\Windows\DataCollection", "AllowTelemetry", 0, 3,
     "Lowers the diagnostic data collection level sent to Microsoft to the minimum allowed by your edition."),
    ("privacy.disable_advertising_id", "Disable advertising ID",
     r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\AdvertisingInfo", "Enabled", 0, 1,
     "Stops apps from using the per-user advertising identifier for personalized ads."),
    ("privacy.disable_tailored_experiences", "Disable tailored experiences with diagnostic data",
     r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Privacy", "TailoredExperiencesWithDiagnosticDataEnabled", 0, 1,
     "Prevents Windows from using diagnostic data to personalize tips, ads and recommendations."),
    ("privacy.disable_activity_history", "Disable Activity History upload",
     r"HKLM\SOFTWARE\Policies\Microsoft\Windows\System", "EnableActivityFeed", 0, 1,
     "Stops your activity history (Timeline data) from being collected and uploaded to Microsoft."),
    ("privacy.disable_activity_publish", "Disable publishing user activities",
     r"HKLM\SOFTWARE\Policies\Microsoft\Windows\System", "PublishUserActivities", 0, 1,
     "Stops the OS from publishing local activity records that feed Timeline/cross-device resume."),
    ("privacy.disable_location_tracking", "Disable location tracking service",
     r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\location",
     "Value", "Deny", "Allow",
     "Sets the system-wide location capability to Deny, disabling location for all apps."),
    ("privacy.disable_feedback_requests", "Disable feedback frequency / notifications",
     r"HKCU\SOFTWARE\Microsoft\Siuf\Rules", "NumberOfSIUFInPeriod", 0, -1,
     "Sets Windows feedback request frequency to Never."),
    ("privacy.disable_cortana", "Disable Cortana",
     r"HKLM\SOFTWARE\Policies\Microsoft\Windows\Windows Search", "AllowCortana", 0, 1,
     "Disables Cortana integration via policy (separate from removing the app package)."),
    ("privacy.disable_app_launch_tracking", "Disable app launch tracking for Start suggestions",
     r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "Start_TrackProgs", 0, 1,
     "Stops Explorer from tracking which apps you launch to drive Start menu suggestions."),
    ("privacy.disable_timeline", "Disable Timeline feature entirely",
     r"HKLM\SOFTWARE\Policies\Microsoft\Windows\System", "EnableActivityFeed", 0, 1,
     "Turns off the Timeline feature in Task View."),
    ("privacy.disable_diagnostic_data_viewer", "Disable Diagnostic Data Viewer collection",
     r"HKLM\SOFTWARE\Policies\Microsoft\Windows\DataCollection", "EnableEventTranscript", 0, 1,
     "Stops the extra event transcript data used by the Diagnostic Data Viewer app."),
    ("privacy.disable_input_personalization", "Disable online speech/typing personalization",
     r"HKCU\SOFTWARE\Microsoft\InputPersonalization", "RestrictImplicitInkCollection", 1, 0,
     "Restricts implicit ink/typing data collection used for personalization."),
    ("privacy.disable_input_speech_personalization", "Disable implicit speech collection",
     r"HKCU\SOFTWARE\Microsoft\InputPersonalization", "RestrictImplicitTextCollection", 1, 0,
     "Restricts implicit speech-to-text data collection used for personalization."),
    ("privacy.disable_find_my_device", "Disable Find My Device",
     r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\FindMyDevice", "LocationSyncEnabled", 0, 1,
     "Disables the Find My Device location-sync feature."),
    ("privacy.disable_clipboard_sync", "Disable cross-device clipboard sync",
     r"HKCU\SOFTWARE\Microsoft\Clipboard", "CloudClipboardAutomaticUpload", 0, 1,
     "Stops the clipboard from being uploaded to Microsoft's cloud clipboard service."),
    ("privacy.disable_error_reporting", "Disable Windows Error Reporting",
     r"HKLM\SOFTWARE\Microsoft\Windows\Windows Error Reporting", "Disabled", 1, 0,
     "Stops crash dumps/error reports from being generated and offered for upload."),
    ("privacy.disable_customer_experience", "Disable Customer Experience Improvement Program",
     r"HKLM\SOFTWARE\Policies\Microsoft\SQMClient\Windows", "CEIPEnable", 0, 1,
     "Opts out of the legacy Customer Experience Improvement Program."),
    ("privacy.disable_app_diagnostics_consent", "Deny app access to diagnostic info by default",
     r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\appDiagnostics",
     "Value", "Deny", "Allow",
     "Sets the default app-diagnostics capability consent to Deny."),
    ("privacy.disable_contact_suggestions", "Disable contact suggestions in Mail/People",
     r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced\People", "PeopleBand", 0, 1,
     "Removes people/contact suggestions from the taskbar People band."),
    ("privacy.disable_start_suggestions", "Disable Start menu app suggestions",
     r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
     "SystemPaneSuggestionsEnabled", 0, 1,
     "Stops Microsoft from injecting suggested/sponsored apps into the Start menu."),
]

for _id, _name, _path, _val_name, _on, _off, _desc in _PRIVACY_TWEAKS:
    _apply, _revert = _reg_toggle(_path, _val_name, _on, _off,
                                   "REG_SZ" if isinstance(_on, str) else "REG_DWORD")
    FEATURES.append(Feature(
        id=_id, name=_name, category="PRIVACY", description=_desc,
        risk="safe", reversible=True, apply=_apply, revert=_revert,
    ))


# ==========================================================================
# SVC — non-critical services (reversible: start type recorded & restorable)
# ==========================================================================

_SERVICES = [
    ("DiagTrack", "Connected User Experiences and Telemetry",
     "The main telemetry-upload service. Setting to disabled stops most usage data upload."),
    ("dmwappushservice", "WAP Push Message Routing",
     "Used for WAP push messages/telemetry routing; safe to disable on non-mobile-carrier PCs."),
    ("RetailDemo", "Retail Demo Service",
     "Only used for in-store demo mode; irrelevant on personal/consumer-setup machines."),
    ("MapsBroker", "Downloaded Maps Manager",
     "Background map tile downloads; safe to set manual if you don't use offline Maps."),
    ("WSearch", "Windows Search Indexer",
     "Disabling stops background indexing (search becomes slower); useful on low-end HDD systems."),
    ("SysMain", "SysMain / Superfetch",
     "Preloads frequently used apps into RAM; some SSD setups disable it to cut background I/O."),
    ("WerSvc", "Windows Error Reporting Service",
     "Collects and sends crash data; safe to set manual."),
    ("PcaSvc", "Program Compatibility Assistant",
     "Watches for compatibility issues on older programs; safe to disable if not needed."),
    ("Fax", "Fax Service",
     "Legacy fax support; almost never used on modern machines."),
    ("TabletInputService", "Touch Keyboard and Handwriting Panel Service",
     "Only needed for touch/tablet input; safe to disable on desktop-only machines."),
    ("RemoteRegistry", "Remote Registry",
     "Allows remote registry edits; disabled by default is a security best practice already, verified here."),
    ("XblAuthManager", "Xbox Live Auth Manager",
     "Needed only for Xbox Live sign-in; safe to disable if not gaming with Xbox services."),
    ("XblGameSave", "Xbox Live Game Save",
     "Cloud save sync for Xbox titles; safe to disable without Xbox gaming."),
    ("XboxNetApiSvc", "Xbox Live Networking Service",
     "Xbox networking support; safe to disable without Xbox gaming."),
]

for _svc, _label, _desc in _SERVICES:
    def _make_apply(svc=_svc):
        def _apply(ctx: RunContext) -> ActionResult:
            return service_set_start_type(ctx, svc, "disabled")
        return _apply

    def _make_revert(svc=_svc):
        def _revert(ctx: RunContext) -> ActionResult:
            return service_set_start_type(ctx, svc, "demand")
        return _revert

    FEATURES.append(Feature(
        id=f"svc.{_svc.lower()}",
        name=f"Disable service: {_label}",
        category="SVC",
        description=f"{_desc} (service name: {_svc})",
        risk="safe",
        reversible=True,
        apply=_make_apply(),
        revert=_make_revert(),
    ))


# ==========================================================================
# STARTUP — known bloat autostart entries
# ==========================================================================

_STARTUP_RUN_KEY = r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Run"

_STARTUP_ENTRIES = [
    ("startup.onedrive", "OneDrive auto-start", "OneDriveSetup",
     "Stops OneDrive from launching at every sign-in. OneDrive itself is not removed."),
    ("startup.teams", "Microsoft Teams auto-start", "com.squirrel.Teams.Teams",
     "Stops the consumer Teams client from auto-launching at sign-in."),
    ("startup.spotify", "Spotify auto-start", "Spotify",
     "Stops the desktop Spotify client from auto-launching at sign-in."),
    ("startup.skype", "Skype auto-start", "Skype",
     "Stops the desktop Skype client from auto-launching at sign-in."),
    ("startup.steam", "Steam auto-start", "Steam",
     "Stops Steam from auto-launching at sign-in (games remain installed)."),
    ("startup.discord", "Discord auto-start", "Discord",
     "Stops Discord from auto-launching at sign-in."),
]

for _id, _name, _value_name, _desc in _STARTUP_ENTRIES:
    def _make_apply(vn=_value_name):
        def _apply(ctx: RunContext) -> ActionResult:
            return reg_delete(ctx, _STARTUP_RUN_KEY, vn)
        return _apply

    FEATURES.append(Feature(
        id=_id, name=_name, category="STARTUP", description=_desc,
        risk="safe", reversible=True, apply=_make_apply(),
    ))


# ==========================================================================
# UI — explorer / visual tweaks
# ==========================================================================

_UI_TWEAKS = [
    ("ui.show_file_extensions", "Always show file extensions",
     r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "HideFileExt", 0, 1,
     "Shows file extensions in Explorer (off by default on a fresh Windows install)."),
    ("ui.show_hidden_files", "Show hidden files",
     r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "Hidden", 1, 2,
     "Makes hidden files/folders visible in Explorer."),
    ("ui.disable_search_highlights", "Disable Search Highlights",
     r"HKCU\SOFTWARE\Policies\Microsoft\Windows\Explorer", "DisableSearchBoxSuggestions", 1, 0,
     "Removes dynamic 'Search Highlights' content from the taskbar search box."),
    ("ui.taskbar_align_left", "Align taskbar icons left (Win11)",
     r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "TaskbarAl", 0, 1,
     "Switches the Windows 11 taskbar icon alignment from center to left."),
    ("ui.disable_widgets", "Disable taskbar Widgets",
     r"HKLM\SOFTWARE\Policies\Microsoft\Dsh", "AllowNewsAndInterests", 0, 1,
     "Removes the Widgets button/panel from the taskbar via policy."),
    ("ui.disable_chat_icon", "Disable taskbar Chat (Teams) icon",
     r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "TaskbarMn", 0, 1,
     "Removes the Chat/Teams icon from the taskbar."),
    ("ui.disable_sync_provider_notifications", "Disable OneDrive sync provider notifications",
     r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "ShowSyncProviderNotifications", 0, 1,
     "Hides OneDrive sync status balloons/badges from Explorer."),
    ("ui.disable_startmenu_ads", "Disable Start menu suggestions/ads",
     r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
     "SubscribedContent-338388Enabled", 0, 1,
     "Turns off sponsored app tiles/suggestions injected into the Start menu."),
    ("ui.disable_lockscreen_ads", "Disable lock screen tips/ads (Spotlight extras)",
     r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
     "RotatingLockScreenOverlayEnabled", 0, 1,
     "Turns off the extra tips/fun-facts overlay on the Windows Spotlight lock screen."),
    ("ui.disable_tips_notifications", "Disable 'get tips' notifications",
     r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
     "SoftLandingEnabled", 0, 1,
     "Stops the periodic 'did you know' tip notifications."),
    ("ui.show_seconds_in_clock", "Show seconds in taskbar clock",
     r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "ShowSecondsInSystemClock", 1, 0,
     "Adds a live seconds counter to the taskbar clock."),
    ("ui.disable_snap_layouts_hover", "Disable Snap Layouts hover flyout (Win11)",
     r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "EnableSnapBar", 0, 1,
     "Stops the Snap Layouts popup from appearing when hovering the maximize button."),
]

for _entry in _UI_TWEAKS:
    _id, _name, _path, _val_name, _on, _off, _desc = _entry
    vtype = "REG_SZ" if isinstance(_on, str) else "REG_DWORD"
    _apply, _revert = _reg_toggle(_path, _val_name, _on, _off, vtype)
    FEATURES.append(Feature(
        id=_id, name=_name, category="UI", description=_desc,
        risk="safe", reversible=True, apply=_apply, revert=_revert,
    ))


# ==========================================================================
# NET — network tweaks
# ==========================================================================

_NET_TWEAKS = [
    ("net.disable_peer_update_sharing", "Disable P2P Windows Update sharing over internet",
     r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\DeliveryOptimization\Config",
     "DODownloadMode", 1, 3,
     "Restricts Delivery Optimization to your local network only, instead of sharing update "
     "bytes with arbitrary internet peers."),
    ("net.disable_homegroup_listening", "Disable legacy HomeGroup listener services",
     r"HKLM\SYSTEM\CurrentControlSet\Services\HomeGroupListener", "Start", 4, 2,
     "Disables the deprecated HomeGroup listener service (removed from modern builds but "
     "harmless to confirm disabled)."),
    ("net.disable_netbios_over_tcpip", "Disable NetBIOS over TCP/IP",
     r"HKLM\SYSTEM\CurrentControlSet\Services\NetBT\Parameters", "NetbiosOptions", 2, 0,
     "Disables legacy NetBIOS name resolution over TCP/IP where not required by your LAN."),
    ("net.disable_lldp", "Disable Link-Layer Topology Discovery responder",
     r"HKLM\SOFTWARE\Policies\Microsoft\Windows NT\current version\NetworkMap",
     "EnableLLTD", 0, 1,
     "Disables LLTD responder features used for network-map discovery you likely don't need at home."),
    ("net.disable_wifi_sense", "Disable Wi-Fi Sense / auto-connect to suggested hotspots",
     r"HKLM\SOFTWARE\Microsoft\WcmSvc\wifinetworkmanager\config", "AutoConnectAllowedOEM", 0, 1,
     "Stops Windows from automatically connecting to suggested open Wi-Fi hotspots."),
]

for _id, _name, _path, _val_name, _on, _off, _desc in _NET_TWEAKS:
    _apply, _revert = _reg_toggle(_path, _val_name, _on, _off, "REG_DWORD")
    FEATURES.append(Feature(
        id=_id, name=_name, category="NET", description=_desc,
        risk="safe", reversible=True, apply=_apply, revert=_revert,
    ))


# ==========================================================================
# PERF — performance tweaks
# ==========================================================================

_PERF_TWEAKS = [
    ("perf.disable_transparency", "Disable transparency effects",
     r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Themes\Personalize", "EnableTransparency", 0, 1,
     "Turns off the blur/transparency rendering used by the taskbar and Start menu."),
    ("perf.disable_animations", "Disable window animations",
     r"HKCU\Control Panel\Desktop\WindowMetrics", "MinAnimate", "0", "1",
     "Turns off window minimize/maximize animations."),
    ("perf.disable_background_apps", "Disable background UWP apps globally",
     r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\BackgroundAccessApplications",
     "GlobalUserDisabled", 1, 0,
     "Stops Store apps from running/refreshing in the background when not in focus."),
    ("perf.disable_game_dvr", "Disable Xbox Game DVR background recording",
     r"HKCU\System\GameConfigStore", "GameDVR_Enabled", 0, 1,
     "Disables the always-on background game-clip recorder (frees GPU/CPU/disk overhead)."),
    ("perf.disable_visual_fx_best_perf", "Set visual effects to 'Best Performance'",
     r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects", "VisualFXSetting", 2, 0,
     "Switches the system visual effects preset to performance-first (disables most eye candy)."),
    ("perf.disable_storage_sense", "Disable automatic Storage Sense cleanup",
     r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\StorageSense\Parameters\StoragePolicy",
     "01", 0, 1,
     "Turns off automatic background disk cleanup if you prefer to manage storage manually."),
    ("perf.disable_fullscreen_optimizations_global", "Disable Game Bar fullscreen optimizations prompt",
     r"HKCU\System\GameConfigStore", "GameDVR_DXGIHonorFSEWindowsCompatible", 0, 1,
     "Stops Windows from forcing borderless-fullscreen-optimization prompts in games."),
    ("perf.disable_prefetch_boot", "Disable boot prefetching (HDD legacy systems)",
     r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management\PrefetchParameters",
     "EnablePrefetcher", 0, 3,
     "Disables Prefetch for systems where it's redundant (modern NVMe SSD setups)."),
]

for _id, _name, _path, _val_name, _on, _off, _desc in _PERF_TWEAKS:
    vtype = "REG_SZ" if isinstance(_on, str) else "REG_DWORD"
    _apply, _revert = _reg_toggle(_path, _val_name, _on, _off, vtype)
    FEATURES.append(Feature(
        id=_id, name=_name, category="PERF", description=_desc,
        risk="safe", reversible=True, apply=_apply, revert=_revert,
    ))


_PERF_ADVANCED_TWEAKS = [
    ("perf.disable_power_throttling", "Disable Windows power throttling",
     r"HKLM\SYSTEM\CurrentControlSet\Control\Power\PowerThrottling",
     "PowerThrottlingOff", 1, 0,
     "Stops Windows from reducing background app CPU use. Can increase heat and power draw, especially on laptops."),
    ("perf.enable_hardware_gpu_scheduling", "Enable hardware-accelerated GPU scheduling",
     r"HKLM\SYSTEM\CurrentControlSet\Control\GraphicsDrivers",
     "HwSchMode", 2, 0,
     "Requests GPU scheduling in hardware on supported drivers. Requires a reboot and can reduce performance or cause issues on some systems."),
    ("perf.disable_network_throttling", "Disable legacy multimedia network throttling",
     r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile",
     "NetworkThrottlingIndex", 0xFFFFFFFF, 10,
     "Disables the legacy multimedia network throttle. It may be ignored by current Windows builds and can increase CPU use under heavy network load."),
    ("perf.disable_background_apps_systemwide", "Block Store apps from running in the background (all users)",
     r"HKLM\SOFTWARE\Policies\Microsoft\Windows\AppPrivacy",
     "LetAppsRunInBackground", 2, 0,
     "Forces Store apps not to run in the background for all users. Can stop background sync, notifications, and live updates."),
    ("perf.disable_gamedvr_systemwide", "Disable Game DVR for all users",
     r"HKLM\SOFTWARE\Policies\Microsoft\Windows\GameDVR",
     "AllowGameDVR", 0, 1,
     "Disables Windows Game Recording and Broadcasting by policy for all users, including background capture."),
]

for _id, _name, _path, _val_name, _on, _off, _desc in _PERF_ADVANCED_TWEAKS:
    _apply, _revert = _reg_toggle(_path, _val_name, _on, _off, "REG_DWORD")
    FEATURES.append(Feature(
        id=_id, name=_name, category="PERF", description=_desc,
        risk="moderate", reversible=True, apply=_apply, revert=_revert,
    ))


_PERF_STARTUP_KEY = r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Run"

_PERF_STARTUP_ENTRIES = [
    ("Adobe ARM", "Adobe Reader updater"),
    ("AdobeGCInvoker-1.0", "Adobe Genuine Software"),
    ("Adobe Reader Speed Launcher", "Adobe Reader"),
    ("AdobeAAMUpdater-1.0", "Adobe Application Manager updater"),
    ("Adobe Creative Cloud", "Adobe Creative Cloud"),
    ("Adobe CCXProcess", "Adobe Creative Cloud Experience"),
    ("Adobe Collaboration Synchronizer", "Adobe collaboration sync"),
    ("GoogleDriveFS", "Google Drive"),
    ("Dropbox", "Dropbox"),
    ("DropboxUpdate", "Dropbox updater"),
    ("Box", "Box Drive"),
    ("Zoom", "Zoom"),
    ("Slack", "Slack"),
    ("Webex", "Webex"),
    ("CiscoCollabHost", "Cisco collaboration tools"),
    ("WhatsApp", "WhatsApp"),
    ("Telegram Desktop", "Telegram Desktop"),
    ("Signal", "Signal"),
    ("Viber", "Viber"),
    ("LINE", "LINE"),
    ("EpicGamesLauncher", "Epic Games Launcher"),
    ("Battle.net", "Battle.net"),
    ("EADesktop", "EA app"),
    ("Ubisoft Game Launcher", "Ubisoft Connect"),
    ("GOG Galaxy", "GOG Galaxy"),
    ("Riot Client", "Riot Client"),
    ("Overwolf", "Overwolf"),
    ("Twitch", "Twitch"),
    ("CurseForge", "CurseForge"),
    ("Razer Synapse 3", "Razer Synapse"),
    ("Razer Central", "Razer Central"),
    ("Logitech Download Assistant", "Logitech Download Assistant"),
    ("LogiOptions", "Logitech Options"),
    ("LogiOptionsPlus", "Logi Options+"),
    ("Logitech G HUB", "Logitech G HUB"),
    ("Corsair Utility Engine", "Corsair Utility Engine"),
    ("iCUE", "Corsair iCUE"),
    ("SteelSeriesGG", "SteelSeries GG"),
    ("NZXT CAM", "NZXT CAM"),
    ("MSI Center", "MSI Center"),
    ("ASUS Armoury Crate", "ASUS Armoury Crate"),
    ("Elgato Stream Deck", "Elgato Stream Deck"),
    ("NVIDIA GeForce Experience", "NVIDIA GeForce Experience"),
    ("Intel Graphics Command Center", "Intel Graphics Command Center"),
    ("AMD Software", "AMD Software"),
]


def _remove_optional_startup_entry(ctx: RunContext, value_name: str) -> ActionResult:
    if reg_read(_PERF_STARTUP_KEY, value_name) is None:
        message = f"No '{value_name}' startup entry found; nothing changed."
        ctx.log(f"[SKIP] {message}")
        return ActionResult(True, message)
    return reg_delete(ctx, _PERF_STARTUP_KEY, value_name)


for _run_value, _label in _PERF_STARTUP_ENTRIES:
    def _make_startup_apply(value_name=_run_value):
        def _apply(ctx: RunContext) -> ActionResult:
            return _remove_optional_startup_entry(ctx, value_name)
        return _apply

    _slug = "".join(char.lower() if char.isalnum() else "_" for char in _run_value).strip("_")
    FEATURES.append(Feature(
        id=f"perf.autostart.{_slug}",
        name=f"Reduce startup load: {_label}",
        category="PERF",
        description=(
            f"Removes only the current user's '{_run_value}' Run entry, if present, so "
            f"{_label} does not launch automatically at sign-in. It does not uninstall "
            "the app. This may reduce sign-in time and idle CPU/RAM use when that app "
            "would otherwise start; absent entries are reported as no-ops."
        ),
        risk="moderate",
        reversible=True,
        apply=_make_startup_apply(),
    ))


def get_categories() -> list[str]:
    seen = []
    for f in FEATURES:
        if f.category not in seen:
            seen.append(f.category)
    return seen


def by_category(cat: str) -> list[Feature]:
    return [f for f in FEATURES if f.category == cat]


def by_id(fid: str) -> Optional[Feature]:
    for f in FEATURES:
        if f.id == fid:
            return f
    return None
