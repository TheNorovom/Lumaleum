from pathlib import Path
import json
import struct
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
MSBUILD_NS = {"m": "http://schemas.microsoft.com/developer/msbuild/2003"}
MANIFEST_NS = {"m": "http://schemas.microsoft.com/appx/manifest/foundation/windows10"}
UAP_NS = {"uap": "http://schemas.microsoft.com/appx/manifest/uap/windows10"}
MP_NS = {"mp": "http://schemas.microsoft.com/appx/2014/phone/manifest"}


class ProjectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project = ET.parse(ROOT / "src/Lumaleum/Lumaleum.csproj").getroot()
        cls.manifest = ET.parse(ROOT / "src/Lumaleum/Package.appxmanifest").getroot()

    def test_target_and_minimum_are_15063(self):
        self.assertEqual(
            self.project.findtext("m:PropertyGroup/m:TargetPlatformVersion", namespaces=MSBUILD_NS),
            "10.0.15063.0",
        )
        self.assertEqual(
            self.project.findtext("m:PropertyGroup/m:TargetPlatformMinVersion", namespaces=MSBUILD_NS),
            "10.0.15063.0",
        )

    def test_debug_and_release_are_native_arm(self):
        groups = self.project.findall("m:PropertyGroup", MSBUILD_NS)
        for configuration in ("Debug", "Release"):
            condition = f"'$(Configuration)|$(Platform)' == '{configuration}|ARM'"
            matches = [group for group in groups if group.attrib.get("Condition") == condition]
            self.assertEqual(len(matches), 1)
            self.assertEqual(matches[0].findtext("m:PlatformTarget", namespaces=MSBUILD_NS), "ARM")
            self.assertEqual(
                matches[0].findtext("m:UseDotNetNativeToolchain", namespaces=MSBUILD_NS),
                "true",
            )

    def test_arm_aot_runtime_is_declared(self):
        project = json.loads((ROOT / "src/Lumaleum/project.json").read_text(encoding="utf-8"))
        self.assertIn("win10-arm-aot", project["runtimes"])

    def test_manifest_targets_windows_mobile_15063(self):
        family = self.manifest.find(".//m:TargetDeviceFamily", MANIFEST_NS)
        self.assertIsNotNone(family)
        self.assertEqual(family.attrib["Name"], "Windows.Mobile")
        self.assertEqual(family.attrib["MinVersion"], "10.0.15063.0")
        self.assertEqual(family.attrib["MaxVersionTested"], "10.0.15063.0")

    def test_package_version_is_1_0(self):
        identity = self.manifest.find("m:Identity", MANIFEST_NS)
        self.assertIsNotNone(identity)
        self.assertEqual(identity.attrib["Version"], "1.0.0.0")

    def test_phone_identity_and_runtime_directives_use_expected_namespaces(self):
        phone_identity = self.manifest.find("mp:PhoneIdentity", MP_NS)
        self.assertIsNotNone(phone_identity)
        identity = self.manifest.find("m:Identity", MANIFEST_NS)
        self.assertEqual(phone_identity.attrib["PhoneProductId"], identity.attrib["Name"])
        directives = ET.parse(ROOT / "src/Lumaleum/Properties/Default.rd.xml").getroot()
        self.assertEqual(directives.tag, "{http://schemas.microsoft.com/netfx/2013/01/metadata}Directives")

    def test_splash_screen_is_inside_visual_elements(self):
        visual_elements = self.manifest.find(".//uap:VisualElements", UAP_NS)
        self.assertIsNotNone(visual_elements)
        self.assertIsNotNone(visual_elements.find("uap:SplashScreen", UAP_NS))

    def test_internet_client_capability_is_declared(self):
        capabilities = [item.attrib.get("Name") for item in self.manifest.findall(".//m:Capability", MANIFEST_NS)]
        self.assertIn("internetClient", capabilities)

    def test_browser_pages_are_registered_in_project(self):
        compile_items = {
            item.attrib.get("Include") for item in self.project.findall(".//m:Compile", MSBUILD_NS)
        }
        page_items = {
            item.attrib.get("Include") for item in self.project.findall(".//m:Page", MSBUILD_NS)
        }
        for name in (
            "BrowserPage.xaml.cs",
            "SettingsPage.xaml.cs",
            "TabsPage.xaml.cs",
            "HistoryPage.xaml.cs",
            "BookmarksPage.xaml.cs",
            "Models\\ServerSettings.cs",
            "Models\\TabItem.cs",
            "Models\\HistoryItem.cs",
            "Models\\BookmarkItem.cs",
            "Services\\BrowserApiClient.cs",
            "Services\\VisualTree.cs",
            "Services\\HistoryStore.cs",
            "Services\\BookmarkStore.cs",
            "Services\\TabManager.cs",
        ):
            self.assertIn(name, compile_items)
        for name in (
            "BrowserPage.xaml",
            "SettingsPage.xaml",
            "TabsPage.xaml",
            "HistoryPage.xaml",
            "BookmarksPage.xaml",
        ):
            self.assertIn(name, page_items)

    def test_startpage_is_default_and_yandex_is_removed(self):
        browser_page = (ROOT / "src/Lumaleum/BrowserPage.xaml.cs").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("https://www.startpage.com/sp/search?query=", browser_page)
        self.assertNotIn("ya.ru", browser_page)
        self.assertNotIn("ya.ru", readme)
        self.assertNotIn("Яндекс", readme)

    def test_browser_input_and_scroll_controls_are_wired(self):
        xaml = (ROOT / "src/Lumaleum/BrowserPage.xaml").read_text(encoding="utf-8")
        code = (ROOT / "src/Lumaleum/BrowserPage.xaml.cs").read_text(encoding="utf-8")
        api_client = (ROOT / "src/Lumaleum/Services/BrowserApiClient.cs").read_text(encoding="utf-8")
        for value in ("Введите текст:", "Отмена", "Отправить", "ScrollUpButton", "ScrollDownButton", "▲", "▼"):
            self.assertIn(value, xaml)
        for value in ("OnInputCancel", "OnScrollUpClick", "OnScrollDownClick", "ScrollPageAsync", "result.Value"):
            self.assertIn(value, code)
        self.assertIn("public string Value", api_client)
        self.assertIn('ContainsKey("value")', api_client)

    def test_navigation_clears_status_and_uses_iphone_coordinates(self):
        code = (ROOT / "src/Lumaleum/BrowserPage.xaml.cs").read_text(encoding="utf-8")
        self.assertIn("position.X / PageImage.ActualWidth * 390", code)
        self.assertIn("position.Y / PageImage.ActualHeight * 844", code)
        for signature in (
            "public async Task NavigateAsync(string input)",
            "public async Task RefreshAsync()",
            "private async Task RenderAsync(string url, bool newTab = false)",
        ):
            start = code.index(signature)
            body = code[start:start + 300]
            self.assertIn("StatusText.Text = string.Empty;", body)
            self.assertIn("StatusText.Visibility = Visibility.Collapsed;", body)

    def test_history_navigation_is_wired(self):
        browser_page = (ROOT / "src/Lumaleum/BrowserPage.xaml.cs").read_text(encoding="utf-8")
        api_client = (ROOT / "src/Lumaleum/Services/BrowserApiClient.cs").read_text(encoding="utf-8")
        main_page = (ROOT / "src/Lumaleum/MainPage.xaml.cs").read_text(encoding="utf-8")
        for value in ("NavigateHistoryAsync", "RenderPageAsync", "UpdateMainPageAddress"):
            self.assertIn(value, browser_page)
        self.assertIn("_api.GoBackAsync", browser_page)
        self.assertIn("_api.GoForwardAsync", browser_page)
        self.assertNotIn("Task.CompletedTask", browser_page)
        self.assertIn("/api/back", api_client)
        self.assertIn("/api/forward", api_client)
        self.assertIn("class NavigationResult", api_client)
        self.assertIn("newTab", browser_page)
        self.assertIn("new_tab=1", api_client)
        self.assertIn("_currentTab.Url = result.Url", browser_page)
        self.assertIn("UpdateAddressBar()", main_page)

    def test_background_polling_is_wired(self):
        browser_page = (ROOT / "src/Lumaleum/BrowserPage.xaml.cs").read_text(encoding="utf-8")
        api_client = (ROOT / "src/Lumaleum/Services/BrowserApiClient.cs").read_text(encoding="utf-8")
        transport = (ROOT / "src/Lumaleum/Networking/AppNetworkTransport.cs").read_text(encoding="utf-8")
        for value in (
            "DispatcherTimer",
            "System.TimeSpan.FromSeconds(2)",
            "OnPollTick",
            "OnNavigatedFrom",
            "_pollTimer.Stop()",
            "PollFrameAsync",
            "SetScreenshotAsync(result.Screenshot, false)",
            "InputPanel.Visibility",
            "result.NotModified",
        ):
            self.assertIn(value, browser_page)
        self.assertIn("/api/poll", api_client)
        self.assertIn("If-None-Match", transport)
        self.assertIn("class PollResult", api_client)

    def test_release_service_and_changelog(self):
        service = (ROOT / "lumaleum.service").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("MemoryHigh=350M", service)
        self.assertIn("MemoryMax=500M", service)
        self.assertIn("MemoryHigh=350M", readme)
        self.assertIn("MemoryMax=500M", readme)
        self.assertIn("## Версии / Changelog", readme)
        self.assertIn("v1.0.0.0", readme)

    def test_scaled_assets_exist_and_are_packaged(self):
        content_items = {
            item.attrib.get("Include") for item in self.project.findall(".//m:Content", MSBUILD_NS)
        }
        names = (
            "Square44x44Logo",
            "Square150x150Logo",
            "Wide310x150Logo",
            "StoreLogo",
            "SplashScreen",
            "LockScreenLogo",
        )
        for name in names:
            for suffix in (".png", ".scale-100.png", ".scale-200.png"):
                relative = "Assets\\" + name + suffix
                self.assertIn(relative, content_items)
                asset = ROOT / "src/Lumaleum" / relative.replace("\\", "/")
                self.assertTrue(asset.is_file(), str(asset))
                data = asset.read_bytes()
                self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
                width, height = struct.unpack("!II", data[16:24])
                self.assertGreater(width, 0)
                self.assertGreater(height, 0)

    def test_manifest_uses_brand_background(self):
        visual_elements = self.manifest.find(".//uap:VisualElements", UAP_NS)
        splash = self.manifest.find(".//uap:SplashScreen", UAP_NS)
        self.assertEqual(visual_elements.attrib["BackgroundColor"], "#071B2B")
        self.assertEqual(splash.attrib["BackgroundColor"], "#071B2B")

    def test_solution_has_arm_configurations(self):
        solution = (ROOT / "Lumaleum.sln").read_text(encoding="utf-8")
        self.assertIn("Debug|ARM = Debug|ARM", solution)
        self.assertIn("Release|ARM = Release|ARM", solution)

    def test_html_snapshot_mode_uses_native_webview(self):
        xaml = (ROOT / "src/Lumaleum/BrowserPage.xaml").read_text(encoding="utf-8")
        code = (ROOT / "src/Lumaleum/BrowserPage.xaml.cs").read_text(encoding="utf-8")
        settings = (ROOT / "src/Lumaleum/Models/ServerSettings.cs").read_text(encoding="utf-8")
        settings_xaml = (ROOT / "src/Lumaleum/SettingsPage.xaml").read_text(encoding="utf-8")
        api_client = (ROOT / "src/Lumaleum/Services/BrowserApiClient.cs").read_text(encoding="utf-8")
        self.assertIn('x:Name="NativeWebView"', xaml)
        self.assertIn("NavigationStarting", xaml)
        self.assertIn("ScriptNotify", xaml)
        self.assertIn("PageScroll", xaml)
        self.assertIn("PageImage", xaml)
        self.assertIn('x:Name="TapOverlay"', xaml)
        self.assertIn("IsHitTestVisible", xaml)
        self.assertIn("UseHtmlSnapshotMode", settings)
        self.assertIn("UseHtmlSnapshotMode = true", settings)
        self.assertIn("HtmlModeToggle", settings_xaml)
        self.assertIn("RenderHtmlSnapshotAsync", code)
        self.assertIn("NavigateToString", code)
        self.assertIn("OnNativeNavigationStarting", code)
        self.assertIn("OnNativeScriptNotify", code)
        self.assertIn("TapOverlay.IsHitTestVisible = false", code)
        self.assertIn("message.ContainsKey(\"idx\")", code)
        self.assertIn("TapOverlay.Visibility = _useHtmlSnapshotMode ? Visibility.Collapsed", code)
        self.assertIn("/api/snapshot", api_client)
        self.assertIn("RenderHtmlSnapshotAsync", api_client)
        self.assertIn("/api/form", api_client)
        self.assertIn("/api/click", api_client)


if __name__ == "__main__":
    unittest.main()
