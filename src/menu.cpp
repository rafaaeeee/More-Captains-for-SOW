#include "menu.h"
#include "mod.h"
#include "settings.h"

#include <algorithm>
#include <cctype>
#include <cfloat>
#include <string>

namespace
{
    bool g_standaloneOpen = false;
    bool g_wasHotkeyDown = false;
    bool g_droveCursor = false;

    std::string SanitizeAsciiLabel(const std::string& input)
    {
        std::string out;
        out.reserve(input.size());
        for (std::size_t i = 0; i < input.size(); ++i)
        {
            const unsigned char c = static_cast<unsigned char>(input[i]);
            if (c < 0x80u)
            {
                out.push_back(static_cast<char>(c));
                continue;
            }
            // UTF-8 2-byte Latin-1 / Latin Extended-A sequences (C3 xx, C5 xx)
            if (c == 0xC3u && i + 1 < input.size())
            {
                const unsigned char n = static_cast<unsigned char>(input[++i]);
                if (n >= 0x80u && n <= 0x85u) out.push_back('A');
                else if (n == 0x87u) out.push_back('C');
                else if (n >= 0x88u && n <= 0x8Bu) out.push_back('E');
                else if (n >= 0x8Cu && n <= 0x8Fu) out.push_back('I');
                else if (n == 0x91u) out.push_back('N');
                else if (n >= 0x92u && n <= 0x96u) out.push_back('O');
                else if (n >= 0x99u && n <= 0x9Cu) out.push_back('U');
                else if (n == 0x9Du) out.push_back('Y');
                else if (n >= 0xA0u && n <= 0xA5u) out.push_back('a');
                else if (n == 0xA7u) out.push_back('c');
                else if (n >= 0xA8u && n <= 0xABu) out.push_back('e');
                else if (n >= 0xACu && n <= 0xAFu) out.push_back('i');
                else if (n == 0xB1u) out.push_back('n');
                else if (n >= 0xB2u && n <= 0xB6u) out.push_back('o');
                else if (n >= 0xB9u && n <= 0xBCu) out.push_back('u');
                else if (n == 0xBDu || n == 0xBFu) out.push_back('y');
                continue;
            }
            if (c == 0xC2u && i + 1 < input.size())
            {
                const unsigned char n = static_cast<unsigned char>(input[++i]);
                if (n == 0xA0u) out.push_back(' ');
                continue;
            }
            if (c == 0xE2u && i + 2 < input.size())
            {
                const unsigned char n1 = static_cast<unsigned char>(input[i + 1]);
                const unsigned char n2 = static_cast<unsigned char>(input[i + 2]);
                i += 2;
                if (n1 == 0x80u && (n2 == 0x93u || n2 == 0x94u)) out.push_back('-');
                else if (n1 == 0x80u && (n2 == 0x98u || n2 == 0x99u)) out.push_back('\'');
                else if (n1 == 0x80u && (n2 == 0x9Cu || n2 == 0x9Du)) out.push_back('"');
                continue;
            }
            // Handle single-byte Latin-1 / Windows-1252 accented chars (fallback when not valid UTF-8)
            if (c >= 0xC0u && c <= 0xC5u) out.push_back('A');
            else if (c == 0xC7u) out.push_back('C');
            else if (c >= 0xC8u && c <= 0xCBu) out.push_back('E');
            else if (c >= 0xCCu && c <= 0xCFu) out.push_back('I');
            else if (c == 0xD1u) out.push_back('N');
            else if (c >= 0xD2u && c <= 0xD6u) out.push_back('O');
            else if (c >= 0xD9u && c <= 0xDCu) out.push_back('U');
            else if (c == 0xDDu) out.push_back('Y');
            else if (c >= 0xE0u && c <= 0xE5u) out.push_back('a');
            else if (c == 0xE7u) out.push_back('c');
            else if (c >= 0xE8u && c <= 0xEBu) out.push_back('e');
            else if (c >= 0xECu && c <= 0xEFu) out.push_back('i');
            else if (c == 0xF1u) out.push_back('n');
            else if (c >= 0xF2u && c <= 0xF6u) out.push_back('o');
            else if (c >= 0xF9u && c <= 0xFCu) out.push_back('u');
            else if (c == 0xFDu || c == 0xFFu) out.push_back('y');
            else if (c == 0x96u || c == 0x97u) out.push_back('-');
            else if (c == 0x91u || c == 0x92u) out.push_back('\'');
            else if (c == 0x93u || c == 0x94u) out.push_back('"');
            else if (c == 0xA0u) out.push_back(' ');
        }
        return out;
    }

    bool ContainsInsensitive(const std::string& value, const char* filter)
    {
        if (!filter || !*filter)
            return true;
        std::string left = value;
        std::string right = filter;
        std::transform(left.begin(), left.end(), left.begin(), [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
        std::transform(right.begin(), right.end(), right.begin(), [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
        return left.find(right) != std::string::npos;
    }

    HWND FindGameWindow()
    {
        static HWND cached = nullptr;
        if (cached && IsWindow(cached))
            return cached;
        HWND fg = GetForegroundWindow();
        DWORD pid = 0;
        if (fg && GetWindowThreadProcessId(fg, &pid) && pid == GetCurrentProcessId())
            cached = fg;
        return cached;
    }
}

void Menu::ShowSettings()
{
    static const char* kHotkeyNames[] = {
        "Insert",
        "Home",
        "End",
        "F8",
        "F9",
        "] (Right Bracket)",
        "\\ (Backslash)"
    };
    if (ImGui::Combo("Standalone Window Hotkey", &Settings::hotkeyIndex, kHotkeyNames, IM_ARRAYSIZE(kHotkeyNames)))
        Settings::SaveSettings();
    ImGui::TextDisabled("Press %s to toggle this window directly (or F10 -> Captain Forms -> Captains).", Settings::GetHotkeyLabel());
    ImGui::Separator();

    ImGui::TextWrapped("Open a captain's Details screen in the Army menu, capture the target, pick a Boss, and convert.");
    ImGui::Spacing();
    ImGui::TextWrapped("Status: %s", Mod::GetStatus());

    const Mod::BundleStatus bs = Mod::GetAllBundleStatus();
    ImGui::Text("Tar-Goroth: Balrog Bundle [%s] | 1H_Whip [%s]",
        bs.balrogLoaded ? "in RAM" : "loading",
        bs.whipLoaded ? "in RAM" : "loading");
    ImGui::Text("Witch-king: Witchking Bundle [%s] | 1HB_WitchKing Mace [%s]",
        bs.witchKingLoaded ? "in RAM" : "loading",
        bs.wkMaceLoaded ? "in RAM" : "loading");
    ImGui::Text("Isildur: Isildur Bundle [%s] | 1HS_Isildur Sword [%s]",
        bs.isildurLoaded ? "in RAM" : "loading",
        bs.isSwordLoaded ? "in RAM" : "loading");
    ImGui::Text("Nazgul Sisters: Sisters Bundle [%s] | Kusarigama [%s]",
        bs.sistersLoaded ? "in RAM" : "loading",
        bs.sickleChainLoaded ? "in RAM" : "loading");
    ImGui::Text("Suladan: ArPharazon Bundle [%s] | 1HS_Suladan Sword [%s]",
        bs.suladanLoaded ? "in RAM" : "loading",
        bs.sulSwordLoaded ? "in RAM" : "loading");
    ImGui::Text("Helm Hammerhand: Hammerhand Bundle [%s] | 1HB_WarHammer [%s]",
        bs.helmLoaded ? "in RAM" : "loading",
        bs.helmHammerLoaded ? "in RAM" : "loading");
    ImGui::Spacing();

    if (ImGui::Button("Capture Selected Captain"))
        Mod::CaptureCurrentCaptain();
    ImGui::SameLine();
    const auto live = Mod::GetLiveCaptain();
    const auto summary = Mod::GetTargetSummary();
    ImGui::Text("Target Captured: %s", summary.valid ? "yes" : "no");
    if (live == 0)
        ImGui::TextDisabled("Open a captain's Details screen so the game updates the live pointer.");

    if (summary.valid)
    {
        const std::string cleanName = SanitizeAsciiLabel(summary.name);
        ImGui::Text("Current Name: %s | Model: %s | Lv %d",
            cleanName.empty() ? "(unnamed)" : cleanName.c_str(),
            summary.characterName.empty() ? "?" : summary.characterName.c_str(),
            summary.level);
        ImGui::Text("Slot: %s | Follower: %s | Bodyguard: %s (%d) | Spawned: %s",
            summary.rowName.empty() ? "?" : summary.rowName.c_str(),
            summary.isFollower ? "yes" : "no",
            summary.isBodyguard ? "yes" : "no",
            summary.bodyguardSlot,
            summary.spawned ? "YES (move away/despawn)" : "no");
        ImGui::Text("Role: %s | Tribe: %s",
            summary.roleName.empty() ? "?" : summary.roleName.c_str(),
            summary.tribeName.empty() ? "?" : summary.tribeName.c_str());
        if (summary.isOverlord)
        {
            ImGui::TextColored(ImVec4(1.0f, 0.35f, 0.35f, 1.0f),
                "WARNING: Target is Overlord. Never set Bosses as online Overlords!");
        }

        static Mod::Address s_lastLevelTarget = 0;
        static int s_targetLevel = 62;
        const Mod::Address curTarget = Mod::GetTargetCaptain();
        if (curTarget != s_lastLevelTarget)
        {
            s_lastLevelTarget = curTarget;
            s_targetLevel = (summary.level > 1) ? summary.level : 62;
        }
        ImGui::AlignTextToFramePadding();
        ImGui::TextUnformatted("Level:");
        ImGui::SameLine();
        ImGui::SetNextItemWidth(84.0f);
        ImGui::InputInt("##NivelBossCaptain", &s_targetLevel, 1, 5);
        s_targetLevel = std::clamp(s_targetLevel, 1, 85);
        ImGui::SameLine();
        if (ImGui::Button("Apply Level"))
            Mod::SetCaptainLevel(s_targetLevel);
        ImGui::SameLine();
        if (ImGui::Button("Lv 62"))
        {
            s_targetLevel = 62;
            Mod::SetCaptainLevel(62);
        }
        ImGui::SameLine();
        if (ImGui::Button("Lv 80"))
        {
            s_targetLevel = 80;
            Mod::SetCaptainLevel(80);
        }
    }

    ImGui::Separator();
    ImGui::TextColored(ImVec4(1.0f, 0.72f, 0.25f, 1.0f), "Boss Captains (TG, WK, Isildur, Sisters, Suladan & Helm) + Cloning");

    int& presetIdx = Mod::SelectedBossPreset();
    ImGui::RadioButton("Tar-Goroth (Balrog)", &presetIdx, 0);
    ImGui::SameLine();
    ImGui::RadioButton("The Witch-king of Angmar", &presetIdx, 1);
    ImGui::RadioButton("Isildur (Nazgul)", &presetIdx, 2);
    ImGui::SameLine();
    ImGui::RadioButton("Nazgul Sisters (2-in-1)", &presetIdx, 3);
    ImGui::RadioButton("Suladan (Nazgul - Head-Exploder)", &presetIdx, 4);
    ImGui::SameLine();
    ImGui::RadioButton("Helm Hammerhand (Nazgul)", &presetIdx, 5);

    const Mod::BossPreset activePreset = (presetIdx == 5)
        ? Mod::BossPreset::Hammerhand
        : ((presetIdx == 4)
            ? Mod::BossPreset::Suladan
            : ((presetIdx == 3)
                ? Mod::BossPreset::NazgulSisters
                : ((presetIdx == 2)
                    ? Mod::BossPreset::Isildur
                    : ((presetIdx == 1) ? Mod::BossPreset::WitchKing : Mod::BossPreset::TarGoroth))));

    static bool makeFollower = true;
    static bool makeBodyguard = true;
    ImGui::Checkbox("Make Follower (Ally)", &makeFollower);
    ImGui::SameLine();
    ImGui::Checkbox("Assign as Bodyguard (if Captain)", &makeBodyguard);

    if (!Mod::IsBossPresetReady(activePreset))
    {
        ImGui::TextDisabled(activePreset == Mod::BossPreset::Hammerhand
            ? "Waiting for Helm Hammerhand records to resolve..."
            : (activePreset == Mod::BossPreset::Suladan
                ? "Waiting for Suladan records to resolve..."
                : (activePreset == Mod::BossPreset::NazgulSisters
                    ? "Waiting for Nazgul Sisters records to resolve..."
                    : (activePreset == Mod::BossPreset::Isildur
                        ? "Waiting for Isildur records to resolve..."
                        : (activePreset == Mod::BossPreset::WitchKing
                            ? "Waiting for Witch-king records to resolve..."
                            : "Waiting for Tar-Goroth records to resolve...")))));
    }

    const char* convertLabel = (activePreset == Mod::BossPreset::Hammerhand)
        ? "Convert to Helm Hammerhand (Nazgul - Drake & Hammer)"
        : ((activePreset == Mod::BossPreset::Suladan)
            ? "Convert to Suladan (Nazgul - Head-Exploder Curse Dome)"
            : ((activePreset == Mod::BossPreset::NazgulSisters)
                ? "Convert to Nazgul Sisters (Twin Bosses - 2-in-1)"
                : ((activePreset == Mod::BossPreset::Isildur)
                    ? "Convert to Isildur (Nazgul - Permanent Warform)"
                    : ((activePreset == Mod::BossPreset::WitchKing)
                        ? "Convert to The Witch-king of Angmar (Full Boss Captain)"
                        : "Convert to Tar-Goroth (Full Boss Captain)"))));
    if (ImGui::Button(convertLabel, ImVec2(-1, 0)))
        Mod::ConvertTargetToSelectedBoss(makeFollower, makeBodyguard, false);

    if (ImGui::Button("Summon Boss / Bodyguard Now (Open World)", ImVec2(-1, 0)))
        Mod::SummonActiveBossNow();

    if (ImGui::Checkbox("Siege/Conquest Auto-Leash (Nazgul Bosses -> Player via 0x41B6B4)", &Settings::autoTeleportEnabled))
        Settings::SaveSettings();
    if (Settings::autoTeleportEnabled)
    {
        ImGui::Indent(14.0f);
        ImGui::SetNextItemWidth(180.0f);
        if (ImGui::SliderInt("Max Distance (m)", &Settings::autoTeleportMaxDistMeters, 15, 40))
            Settings::SaveSettings();
        if (ImGui::Checkbox("Override: Force Leash Outside Siege Too", &Settings::forceSiegeLeash))
            Settings::SaveSettings();
        if (Settings::forceSiegeLeash)
        {
            ImGui::TextColored(ImVec4(1.0f, 0.78f, 0.35f, 1.0f), "Leash Status: FORCED ACTIVE (Manual Override)");
        }
        else if (Mod::IsSiegeModeActive())
        {
            ImGui::TextColored(ImVec4(0.45f, 0.95f, 0.55f, 1.0f), "Leash Status: ACTIVE (Siege/Conquest Detected)");
        }
        else
        {
            ImGui::TextColored(ImVec4(0.75f, 0.85f, 0.95f, 1.0f), "Leash Status: Standby (Open World uses native .gamedb v24)");
        }
        ImGui::Unindent(14.0f);
    }

    if (ImGui::Checkbox("Mute All Mod Boss Voices", &Settings::muteAllBossVoices))
    {
        Settings::SaveSettings();
        Mod::SyncVoiceMuteFlags();
    }
    ImGui::SameLine();
    if (Mod::IsAnyVoiceMuted())
        ImGui::TextColored(ImVec4(1.0f, 0.55f, 0.45f, 1.0f), "[ACTIVE | blocked=%u]", Mod::GetVoiceMuteBlockedCount());
    else
        ImGui::TextDisabled("[OFF | blocked=%u]", Mod::GetVoiceMuteBlockedCount());
    if (ImGui::TreeNode("Per-Boss Voice Mute"))
    {
        static const char* kBossVoiceLabels[6] = {
            "Tar-Goroth (Balrog)",
            "The Witch-king of Angmar",
            "Isildur (Nazgul)",
            "Nazgul Sisters (2-in-1)",
            "Suladan (Nazgul)",
            "Helm Hammerhand (Nazgul)"
        };
        if (Settings::muteAllBossVoices)
            ImGui::TextDisabled("Master mute is ON (all 6 bosses silenced). Uncheck above to use individual toggles.");
        for (int i = 0; i < 6; ++i)
        {
            if (ImGui::Checkbox(kBossVoiceLabels[i], &Settings::muteBossVoice[i]))
            {
                Settings::SaveSettings();
                Mod::SyncVoiceMuteFlags();
            }
        }
        ImGui::TreePop();
    }

    if (ImGui::Button("Save Current Target as Template"))
        Mod::SaveTargetAsTemplate();
    ImGui::SameLine();
    if (ImGui::Button("Clone Template to This Captain"))
        Mod::CloneTemplateToTarget(makeFollower, makeBodyguard, false);
    if (ImGui::Button("Fix Garrison Trait-Lock (Selected Follower)"))
        Mod::RequestGarrisonTraitLockFix();

    const std::string tplText = SanitizeAsciiLabel(Mod::GetTemplateSummary());
    ImGui::TextWrapped("Template: %s", tplText.c_str());
    if (!summary.lastAction.empty())
        ImGui::TextWrapped("Result: %s", SanitizeAsciiLabel(summary.lastAction).c_str());

    ImGui::Separator();
    if (ImGui::CollapsingHeader("Advanced Manual Controls (Class / Appearance / Weapon)"))
    {
        ImGui::TextWrapped("Class alone does not change appearance; use these selectors for manual tweaks only.");

        ImGui::InputText("Filter classes", Mod::ClassFilter(), 96);
        const auto& classes = Mod::GetClasses();
        if (classes.empty())
        {
            ImGui::TextDisabled("Character/Models list is not loaded yet.");
            return;
        }

        int& selected = Mod::SelectedClass();
        if (ImGui::BeginListBox("##class-list", ImVec2(-FLT_MIN, 180.0f)))
        {
            for (int i = 0; i < static_cast<int>(classes.size()); ++i)
            {
                if (!ContainsInsensitive(classes[i].first, Mod::ClassFilter()))
                    continue;
                const bool isSelected = selected == i;
                if (ImGui::Selectable(classes[i].first.c_str(), isSelected))
                    selected = i;
                if (isSelected)
                    ImGui::SetItemDefaultFocus();
            }
            ImGui::EndListBox();
        }

        if (selected >= 0 && selected < static_cast<int>(classes.size()))
            ImGui::Text("Selected class: %s", classes[selected].first.c_str());

        if (ImGui::Button("Apply Class to Captured Captain", ImVec2(-1, 0)))
        {
            if (selected < 0 || selected >= static_cast<int>(classes.size()))
                ImGui::OpenPopup("Select a class");
            else if (!Mod::GetTargetCaptain())
                ImGui::OpenPopup("Capture a captain");
            else if (!Mod::ApplyClass(classes[selected].second))
                ImGui::OpenPopup("Could not apply");
            else
                ImGui::OpenPopup("Class applied");
        }

        if (ImGui::BeginPopup("Select a class"))
        {
            ImGui::TextUnformatted("Choose a class from the list first.");
            ImGui::EndPopup();
        }
        if (ImGui::BeginPopup("Capture a captain"))
        {
            ImGui::TextUnformatted("Open a captain's Details screen in the Army menu and capture the target.");
            ImGui::EndPopup();
        }
        if (ImGui::BeginPopup("Could not apply"))
        {
            ImGui::TextUnformatted("Target memory is not accessible. Recapture the captain with Details open.");
            ImGui::EndPopup();
        }
        if (ImGui::BeginPopup("Class applied"))
        {
            ImGui::TextUnformatted("Class applied. Check the captain before saving.");
            ImGui::EndPopup();
        }

        ImGui::Separator();
        if (ImGui::Button("Restore Captured Appearance / Equipment", ImVec2(-1, 0)))
        {
            if (!Mod::GetTargetCaptain())
                ImGui::OpenPopup("Capture a captain");
            else if (!Mod::RestoreCapturedLook())
                ImGui::OpenPopup("Could not restore appearance");
            else
                ImGui::OpenPopup("Appearance restored");
        }
        if (ImGui::BeginPopup("Could not restore appearance"))
        {
            ImGui::TextUnformatted("Recapture the captain with Details open before editing.");
            ImGui::EndPopup();
        }
        if (ImGui::BeginPopup("Appearance restored"))
        {
            ImGui::TextUnformatted("All six visual/equipment fields were restored to the captured state.");
            ImGui::EndPopup();
        }

        static const char* lookSlots[] = {
            "Base model", "Body model", "Head model", "Hair model",
            "Left weapon (data)", "Left weapon (visual)"
        };
        int& lookSlot = Mod::SelectedLookSlot();
        if (ImGui::Combo("Visual slot", &lookSlot, lookSlots, IM_ARRAYSIZE(lookSlots)))
            Mod::SelectedLookEntry() = -1;

        ImGui::InputText("Filter assets", Mod::LookFilter(), 96);
        const auto& lookCatalog = Mod::GetLookCatalog(static_cast<Mod::LookSlot>(lookSlot));
        if (lookCatalog.empty())
        {
            ImGui::TextDisabled("Asset list for this slot is not loaded yet.");
        }
        else
        {
            int& selectedLook = Mod::SelectedLookEntry();
            if (ImGui::BeginListBox("##look-list", ImVec2(-FLT_MIN, 150.0f)))
            {
                for (int i = 0; i < static_cast<int>(lookCatalog.size()); ++i)
                {
                    if (!ContainsInsensitive(lookCatalog[i].first, Mod::LookFilter()))
                        continue;
                    const bool isSelected = selectedLook == i;
                    if (ImGui::Selectable(lookCatalog[i].first.c_str(), isSelected))
                        selectedLook = i;
                    if (isSelected)
                        ImGui::SetItemDefaultFocus();
                }
                ImGui::EndListBox();
            }

            if (selectedLook >= 0 && selectedLook < static_cast<int>(lookCatalog.size()))
                ImGui::TextWrapped("Selected asset: %s", lookCatalog[selectedLook].first.c_str());

            if (ImGui::Button("Apply Asset to Selected Slot", ImVec2(-1, 0)))
            {
                if (selectedLook < 0 || selectedLook >= static_cast<int>(lookCatalog.size()))
                    ImGui::OpenPopup("Select an asset");
                else if (!Mod::GetTargetCaptain())
                    ImGui::OpenPopup("Capture a captain");
                else if (!Mod::ApplyLook(static_cast<Mod::LookSlot>(lookSlot), lookCatalog[selectedLook].second))
                    ImGui::OpenPopup("Could not apply asset");
                else
                    ImGui::OpenPopup("Asset applied");
            }

            if (ImGui::BeginPopup("Select an asset"))
            {
                ImGui::TextUnformatted("Choose an asset from the list first.");
                ImGui::EndPopup();
            }
            if (ImGui::BeginPopup("Could not apply asset"))
            {
                ImGui::TextUnformatted("Captain visual field is not accessible. Recapture with Details open.");
                ImGui::EndPopup();
            }
            if (ImGui::BeginPopup("Asset applied"))
            {
                ImGui::TextUnformatted("Asset applied. Check the captain before saving.");
                ImGui::EndPopup();
            }
        }
    }
}

void Menu::DrawOverlay()
{
    Mod::TickPeriodicProtections();

    const bool keyDown = (GetAsyncKeyState(Settings::GetHotkeyVK()) & 0x8000) != 0;
    const bool newlyPressed = keyDown && !g_wasHotkeyDown;
    g_wasHotkeyDown = keyDown;

    if (!g_standaloneOpen && !newlyPressed)
    {
        if (g_droveCursor)
        {
            ImGui::GetIO().MouseDrawCursor = false;
            g_droveCursor = false;
        }
        return;
    }

    HWND gameHwnd = FindGameWindow();
    const bool gameFocused = gameHwnd && (GetForegroundWindow() == gameHwnd);
    if (newlyPressed && gameFocused)
        g_standaloneOpen = !g_standaloneOpen;

    auto* menuApi = ModLoader::MenuAPI::GetSingleton();
    const bool f10Open = menuApi ? menuApi->IsMenuOpen() : false;

    if (!g_standaloneOpen || f10Open)
    {
        if (g_droveCursor)
        {
            ImGui::GetIO().MouseDrawCursor = false;
            g_droveCursor = false;
        }
        return;
    }

    // Feed mouse position & left click to ImGui when F10 loader menu is closed
    if (gameFocused)
    {
        ImGuiIO& io = ImGui::GetIO();
        io.MouseDrawCursor = true;
        g_droveCursor = true;
        POINT pt{};
        if (GetCursorPos(&pt) && ScreenToClient(gameHwnd, &pt))
            io.MousePos = ImVec2(static_cast<float>(pt.x), static_cast<float>(pt.y));
        io.MouseDown[0] = (GetAsyncKeyState(VK_LBUTTON) & 0x8000) != 0;
        io.MouseDown[1] = (GetAsyncKeyState(VK_RBUTTON) & 0x8000) != 0;
    }

    ImGui::SetNextWindowSize(ImVec2(560.0f, 560.0f), ImGuiCond_FirstUseEver);
    const std::string title = std::string("Captain Forms v0.10.10 - Boss Captains (TG / WK / Isildur / Sisters / Suladan / Helm) [") + Settings::GetHotkeyLabel() + "]###CaptainFormsStandalone";
    if (ImGui::Begin(title.c_str(), &g_standaloneOpen))
    {
        Menu::ShowSettings();
    }
    ImGui::End();
}

void Menu::ShowImGuiDemoWindow()
{
}
