#include "menu.h"
#include "mod.h"
#include "settings.h"

#include <windowsx.h>

#include <algorithm>
#include <atomic>
#include <cfloat>
#include <cstdio>
#include <string>

namespace
{
    std::atomic<bool> g_standaloneOpen{ false };
    std::atomic<bool> g_wePausedGame{ false };
    bool g_wasHotkeyDown = false;
    bool g_droveCursor = false;
    bool g_makeFollower = true;
    bool g_makeBodyguard = true;

    // Safe WndProc subclass state (swallows mouse/wheel/keyboard/raw-input while F8 is open)
    HWND g_hookedHwnd = nullptr;
    WNDPROC g_origWndProc = nullptr;
    std::atomic<bool> g_wndProcInstalled{ false };

    // -------------------------------------------------------------------------
    // Palette: Shadow of War (Obsidian Charcoal & Aged One Ring Gold)
    // -------------------------------------------------------------------------
    constexpr ImVec4 ColWindowBg      = ImVec4(0.071f, 0.075f, 0.086f, 0.95f); // #121316
    constexpr ImVec4 ColCardBg        = ImVec4(0.102f, 0.114f, 0.141f, 0.98f); // #1A1D24
    constexpr ImVec4 ColFrameBg       = ImVec4(0.082f, 0.090f, 0.114f, 1.00f); // #15171D
    constexpr ImVec4 ColFrameHover    = ImVec4(0.157f, 0.141f, 0.110f, 1.00f);
    constexpr ImVec4 ColFrameActive   = ImVec4(0.220f, 0.180f, 0.106f, 1.00f);
    constexpr ImVec4 ColBorderBronze  = ImVec4(0.353f, 0.275f, 0.137f, 0.85f); // #5A4623
    constexpr ImVec4 ColGoldBright    = ImVec4(0.898f, 0.737f, 0.369f, 1.00f); // #E5BC5E
    constexpr ImVec4 ColGold          = ImVec4(0.831f, 0.643f, 0.243f, 1.00f); // #D4A43E
    constexpr ImVec4 ColGoldAccent    = ImVec4(0.784f, 0.616f, 0.275f, 1.00f); // #C89D46
    constexpr ImVec4 ColGoldDeep      = ImVec4(0.650f, 0.480f, 0.160f, 1.00f);
    constexpr ImVec4 ColGoldTitleBg   = ImVec4(0.110f, 0.098f, 0.071f, 0.98f);
    constexpr ImVec4 ColGoldTitleAct  = ImVec4(0.165f, 0.133f, 0.075f, 0.98f);
    constexpr ImVec4 ColBtnSecondary  = ImVec4(0.145f, 0.153f, 0.184f, 1.00f);
    constexpr ImVec4 ColBtnSecHover   = ImVec4(0.225f, 0.192f, 0.125f, 1.00f);
    constexpr ImVec4 ColBtnSecActive  = ImVec4(0.300f, 0.245f, 0.135f, 1.00f);
    constexpr ImVec4 ColTextWarm      = ImVec4(0.925f, 0.918f, 0.894f, 1.00f); // #ECEAE4
    constexpr ImVec4 ColTextMuted     = ImVec4(0.620f, 0.639f, 0.682f, 1.00f); // #9EA3AE
    constexpr ImVec4 ColInkDark       = ImVec4(0.071f, 0.075f, 0.086f, 1.00f); // #121316
    constexpr ImVec4 ColStatusOk      = ImVec4(0.369f, 0.859f, 0.514f, 1.00f); // #5EDB83
    constexpr ImVec4 ColStatusAmber   = ImVec4(0.941f, 0.725f, 0.322f, 1.00f); // #F0B952
    constexpr ImVec4 ColStatusRed     = ImVec4(0.920f, 0.355f, 0.355f, 1.00f); // #EB5B5B

    constexpr ImU32 ColU32CardIdle       = IM_COL32(28, 31, 39, 245);
    constexpr ImU32 ColU32CardHover      = IM_COL32(43, 38, 28, 250);
    constexpr ImU32 ColU32CardSelected   = IM_COL32(52, 41, 22, 255);
    constexpr ImU32 ColU32BorderIdle     = IM_COL32(74, 60, 35, 190);
    constexpr ImU32 ColU32BorderHover    = IM_COL32(180, 138, 58, 230);
    constexpr ImU32 ColU32BorderSelected = IM_COL32(229, 188, 94, 255);
    constexpr ImU32 ColU32DotOk          = IM_COL32(94, 219, 131, 255);
    constexpr ImU32 ColU32DotWait        = IM_COL32(240, 185, 82, 255);

    constexpr float kCardPadX = 10.0f;
    constexpr float kCardPadY = 8.0f;

    // -------------------------------------------------------------------------
    // Pause & WndProc Input-Blocking Helpers
    // -------------------------------------------------------------------------
    LRESULT CALLBACK Hooked_WndProc(HWND hwnd, UINT msg, WPARAM wParam, LPARAM lParam);

    void ReleasePauseIfOwned()
    {
        if (!g_wePausedGame.load(std::memory_order_acquire))
            return;
        if (g_wePausedGame.exchange(false, std::memory_order_acq_rel))
        {
            if (auto* api = ModLoader::MenuAPI::GetSingleton())
                api->SetGamePaused(false);
        }
    }

    void AcquirePauseIfNeeded(bool wantPaused)
    {
        auto* api = ModLoader::MenuAPI::GetSingleton();
        if (!api)
            return;

        if (wantPaused)
        {
            if (!g_wePausedGame.load(std::memory_order_acquire))
            {
                api->SetGamePaused(true);
                g_wePausedGame.store(true, std::memory_order_release);
            }
        }
        else
        {
            ReleasePauseIfOwned();
        }
    }

    void ClearImGuiInputState()
    {
        if (!ImGui::GetCurrentContext())
            return;
        ImGuiIO& io = ImGui::GetIO();
        io.MouseDrawCursor = false;
        g_droveCursor = false;
        for (int b = 0; b < 5; ++b)
            io.AddMouseButtonEvent(b, false);
        io.AddKeyEvent(ImGuiMod_Ctrl, false);
        io.AddKeyEvent(ImGuiMod_Shift, false);
        io.AddKeyEvent(ImGuiMod_Alt, false);
    }

    ImGuiKey MapVkToImGuiKey(WPARAM vk)
    {
        if (vk >= '0' && vk <= '9')
            return static_cast<ImGuiKey>(ImGuiKey_0 + (vk - '0'));
        if (vk >= VK_NUMPAD0 && vk <= VK_NUMPAD9)
            return static_cast<ImGuiKey>(ImGuiKey_Keypad0 + (vk - VK_NUMPAD0));
        if (vk >= 'A' && vk <= 'Z')
            return static_cast<ImGuiKey>(ImGuiKey_A + (vk - 'A'));

        switch (vk)
        {
        case VK_TAB:      return ImGuiKey_Tab;
        case VK_LEFT:     return ImGuiKey_LeftArrow;
        case VK_RIGHT:    return ImGuiKey_RightArrow;
        case VK_UP:       return ImGuiKey_UpArrow;
        case VK_DOWN:     return ImGuiKey_DownArrow;
        case VK_PRIOR:    return ImGuiKey_PageUp;
        case VK_NEXT:     return ImGuiKey_PageDown;
        case VK_HOME:     return ImGuiKey_Home;
        case VK_END:      return ImGuiKey_End;
        case VK_DELETE:   return ImGuiKey_Delete;
        case VK_BACK:     return ImGuiKey_Backspace;
        case VK_SPACE:    return ImGuiKey_Space;
        case VK_RETURN:   return ImGuiKey_Enter;
        case VK_ESCAPE:   return ImGuiKey_Escape;
        case VK_SUBTRACT: return ImGuiKey_KeypadSubtract;
        case VK_ADD:      return ImGuiKey_KeypadAdd;
        case VK_OEM_MINUS:return ImGuiKey_Minus;
        case VK_OEM_PLUS: return ImGuiKey_Equal;
        case VK_CONTROL:
        case VK_LCONTROL:
        case VK_RCONTROL: return ImGuiKey_LeftCtrl;
        case VK_SHIFT:
        case VK_LSHIFT:
        case VK_RSHIFT:   return ImGuiKey_LeftShift;
        default:          return ImGuiKey_None;
        }
    }

    void UpdateImGuiModifiers(ImGuiIO& io)
    {
        io.AddKeyEvent(ImGuiMod_Ctrl, (GetKeyState(VK_CONTROL) & 0x8000) != 0);
        io.AddKeyEvent(ImGuiMod_Shift, (GetKeyState(VK_SHIFT) & 0x8000) != 0);
        io.AddKeyEvent(ImGuiMod_Alt, (GetKeyState(VK_MENU) & 0x8000) != 0);
    }

    void RestoreWndProc()
    {
        if (!g_wndProcInstalled.load(std::memory_order_acquire))
            return;

        HWND hwnd = g_hookedHwnd;
        WNDPROC orig = g_origWndProc;
        g_wndProcInstalled.store(false, std::memory_order_release);
        g_hookedHwnd = nullptr;
        g_origWndProc = nullptr;

        if (hwnd && orig && IsWindow(hwnd))
        {
            const LONG_PTR cur = GetWindowLongPtrW(hwnd, GWLP_WNDPROC);
            if (cur == reinterpret_cast<LONG_PTR>(Hooked_WndProc))
                SetWindowLongPtrW(hwnd, GWLP_WNDPROC, reinterpret_cast<LONG_PTR>(orig));
        }
    }

    LRESULT CALLBACK Hooked_WndProc(HWND hwnd, UINT msg, WPARAM wParam, LPARAM lParam)
    {
        WNDPROC orig = g_origWndProc;
        if (!orig)
            return DefWindowProcW(hwnd, msg, wParam, lParam);

        if (msg == WM_DESTROY)
        {
            ReleasePauseIfOwned();
            g_standaloneOpen.store(false, std::memory_order_release);
            g_wndProcInstalled.store(false, std::memory_order_release);
            g_hookedHwnd = nullptr;
            g_origWndProc = nullptr;
            if (IsWindow(hwnd))
                SetWindowLongPtrW(hwnd, GWLP_WNDPROC, reinterpret_cast<LONG_PTR>(orig));
            return CallWindowProcW(orig, hwnd, msg, wParam, lParam);
        }

        auto* api = ModLoader::MenuAPI::GetSingleton();
        const bool f10Open = api ? api->IsMenuOpen() : false;
        const bool open = g_standaloneOpen.load(std::memory_order_acquire);

        if (!open || f10Open)
            return CallWindowProcW(orig, hwnd, msg, wParam, lParam);

        // Focus loss: immediately unpause & clear held inputs, pass straight through
        if (msg == WM_KILLFOCUS || (msg == WM_ACTIVATE && LOWORD(wParam) == WA_INACTIVE))
        {
            ReleasePauseIfOwned();
            ClearImGuiInputState();
            return CallWindowProcW(orig, hwnd, msg, wParam, lParam);
        }

        // Never block Alt+Tab / Alt+F4 / system hotkeys
        if (msg == WM_SYSKEYDOWN || msg == WM_SYSKEYUP || msg == WM_SYSCHAR || msg == WM_SYSCOMMAND)
            return CallWindowProcW(orig, hwnd, msg, wParam, lParam);

        ImGuiIO* io = ImGui::GetCurrentContext() ? &ImGui::GetIO() : nullptr;

        switch (msg)
        {
        case WM_MOUSEWHEEL:
            if (io)
                io->AddMouseWheelEvent(0.0f, static_cast<float>(GET_WHEEL_DELTA_WPARAM(wParam)) / static_cast<float>(WHEEL_DELTA));
            return 0;

        case WM_MOUSEHWHEEL:
            if (io)
                io->AddMouseWheelEvent(static_cast<float>(GET_WHEEL_DELTA_WPARAM(wParam)) / static_cast<float>(WHEEL_DELTA), 0.0f);
            return 0;

        case WM_MOUSEMOVE:
            if (io)
                io->AddMousePosEvent(static_cast<float>(GET_X_LPARAM(lParam)), static_cast<float>(GET_Y_LPARAM(lParam)));
            return 0;

        case WM_LBUTTONDOWN:
        case WM_LBUTTONDBLCLK:
            if (io)
                io->AddMouseButtonEvent(0, true);
            return 0;

        case WM_LBUTTONUP:
            if (io)
                io->AddMouseButtonEvent(0, false);
            return 0;

        case WM_RBUTTONDOWN:
        case WM_RBUTTONDBLCLK:
            if (io)
                io->AddMouseButtonEvent(1, true);
            return 0;

        case WM_RBUTTONUP:
            if (io)
                io->AddMouseButtonEvent(1, false);
            return 0;

        case WM_MBUTTONDOWN:
        case WM_MBUTTONDBLCLK:
            if (io)
                io->AddMouseButtonEvent(2, true);
            return 0;

        case WM_MBUTTONUP:
            if (io)
                io->AddMouseButtonEvent(2, false);
            return 0;

        case WM_XBUTTONDOWN:
        case WM_XBUTTONDBLCLK:
            if (io)
                io->AddMouseButtonEvent((GET_XBUTTON_WPARAM(wParam) == XBUTTON1) ? 3 : 4, true);
            return TRUE;

        case WM_XBUTTONUP:
            if (io)
                io->AddMouseButtonEvent((GET_XBUTTON_WPARAM(wParam) == XBUTTON1) ? 3 : 4, false);
            return TRUE;

        case WM_INPUT:
            // Must go to DefWindowProcW (not game WndProc) to release raw input buffer cleanly
            return DefWindowProcW(hwnd, msg, wParam, lParam);

        case WM_SETCURSOR:
            if (LOWORD(lParam) == HTCLIENT)
                return TRUE;
            break;

        case WM_CHAR:
            if (io && wParam > 0 && wParam < 0x10000)
                io->AddInputCharacterUTF16(static_cast<ImWchar16>(wParam));
            return 0;

        case WM_KEYDOWN:
        case WM_KEYUP:
        {
            const bool isDown = (msg == WM_KEYDOWN);
            const WPARAM hotkeyVk = static_cast<WPARAM>(Settings::GetHotkeyVK());
            // Never block toggle hotkey, F10, Alt, or Alt+Tab
            if (wParam == hotkeyVk || wParam == VK_F10 || wParam == VK_MENU || wParam == VK_LMENU || wParam == VK_RMENU)
                return CallWindowProcW(orig, hwnd, msg, wParam, lParam);
            if (wParam == VK_TAB && (GetKeyState(VK_MENU) & 0x8000) != 0)
                return CallWindowProcW(orig, hwnd, msg, wParam, lParam);

            if (io)
            {
                UpdateImGuiModifiers(*io);
                const ImGuiKey key = MapVkToImGuiKey(wParam);
                if (key != ImGuiKey_None)
                    io->AddKeyEvent(key, isDown);
            }
            return 0;
        }

        default:
            break;
        }

        return CallWindowProcW(orig, hwnd, msg, wParam, lParam);
    }

    void EnsureWndProcInstalled(HWND hwnd)
    {
        if (!hwnd || !IsWindow(hwnd))
            return;
        if (g_wndProcInstalled.load(std::memory_order_acquire) && g_hookedHwnd == hwnd)
            return;

        if (g_wndProcInstalled.load(std::memory_order_acquire) && g_hookedHwnd != hwnd)
            RestoreWndProc();

        const LONG_PTR prev = SetWindowLongPtrW(hwnd, GWLP_WNDPROC, reinterpret_cast<LONG_PTR>(Hooked_WndProc));
        if (prev != 0)
        {
            g_hookedHwnd = hwnd;
            g_origWndProc = reinterpret_cast<WNDPROC>(prev);
            g_wndProcInstalled.store(true, std::memory_order_release);
        }
    }

    // -------------------------------------------------------------------------
    // RAII Scoped Theme (NEVER mutates ImGui::GetStyle() globally!)
    // -------------------------------------------------------------------------
    struct ScopedSoWTheme
    {
        int colorsPushed = 0;
        int varsPushed = 0;

        void PushColor(ImGuiCol idx, const ImVec4& col)
        {
            ImGui::PushStyleColor(idx, col);
            ++colorsPushed;
        }
        void PushVar(ImGuiStyleVar idx, float val)
        {
            ImGui::PushStyleVar(idx, val);
            ++varsPushed;
        }
        void PushVar(ImGuiStyleVar idx, const ImVec2& val)
        {
            ImGui::PushStyleVar(idx, val);
            ++varsPushed;
        }

        ScopedSoWTheme()
        {
            PushColor(ImGuiCol_Text,                  ColTextWarm);
            PushColor(ImGuiCol_TextDisabled,          ColTextMuted);
            PushColor(ImGuiCol_WindowBg,              ColWindowBg);
            PushColor(ImGuiCol_ChildBg,               ColCardBg);
            PushColor(ImGuiCol_PopupBg,               ImVec4(0.086f, 0.094f, 0.114f, 0.98f));
            PushColor(ImGuiCol_Border,                ColBorderBronze);
            PushColor(ImGuiCol_BorderShadow,          ImVec4(0.0f, 0.0f, 0.0f, 0.0f));
            PushColor(ImGuiCol_FrameBg,               ColFrameBg);
            PushColor(ImGuiCol_FrameBgHovered,        ColFrameHover);
            PushColor(ImGuiCol_FrameBgActive,         ColFrameActive);
            PushColor(ImGuiCol_TitleBg,               ColGoldTitleBg);
            PushColor(ImGuiCol_TitleBgActive,         ColGoldTitleAct);
            PushColor(ImGuiCol_TitleBgCollapsed,      ColGoldTitleBg);
            PushColor(ImGuiCol_ScrollbarBg,           ImVec4(0.055f, 0.059f, 0.071f, 0.70f));
            PushColor(ImGuiCol_ScrollbarGrab,         ColBorderBronze);
            PushColor(ImGuiCol_ScrollbarGrabHovered,  ColGoldAccent);
            PushColor(ImGuiCol_ScrollbarGrabActive,   ColGoldBright);
            PushColor(ImGuiCol_CheckMark,             ColGoldBright);
            PushColor(ImGuiCol_SliderGrab,            ColGold);
            PushColor(ImGuiCol_SliderGrabActive,      ColGoldBright);
            PushColor(ImGuiCol_Button,                ColBtnSecondary);
            PushColor(ImGuiCol_ButtonHovered,         ColBtnSecHover);
            PushColor(ImGuiCol_ButtonActive,          ColBtnSecActive);
            PushColor(ImGuiCol_Header,                ImVec4(0.240f, 0.190f, 0.095f, 0.85f));
            PushColor(ImGuiCol_HeaderHovered,         ImVec4(0.320f, 0.250f, 0.120f, 0.95f));
            PushColor(ImGuiCol_HeaderActive,          ImVec4(0.390f, 0.305f, 0.140f, 1.00f));
            PushColor(ImGuiCol_Separator,             ColBorderBronze);
            PushColor(ImGuiCol_SeparatorHovered,      ColGoldAccent);
            PushColor(ImGuiCol_SeparatorActive,       ColGoldBright);
            PushColor(ImGuiCol_Tab,                   ImVec4(0.118f, 0.122f, 0.145f, 1.00f));
            PushColor(ImGuiCol_TabHovered,            ImVec4(0.310f, 0.240f, 0.110f, 1.00f));
            PushColor(ImGuiCol_TabActive,             ImVec4(0.420f, 0.320f, 0.130f, 1.00f));
            PushColor(ImGuiCol_TabUnfocused,          ImVec4(0.100f, 0.104f, 0.125f, 1.00f));
            PushColor(ImGuiCol_TabUnfocusedActive,    ImVec4(0.260f, 0.205f, 0.095f, 1.00f));
            PushColor(ImGuiCol_TableHeaderBg,         ImVec4(0.145f, 0.125f, 0.082f, 1.00f));
            PushColor(ImGuiCol_TableBorderStrong,     ColBorderBronze);
            PushColor(ImGuiCol_TableBorderLight,      ImVec4(0.250f, 0.200f, 0.110f, 0.45f));
            PushColor(ImGuiCol_TableRowBg,            ImVec4(0.0f, 0.0f, 0.0f, 0.0f));
            PushColor(ImGuiCol_TableRowBgAlt,         ImVec4(1.0f, 0.90f, 0.65f, 0.03f));

            PushVar(ImGuiStyleVar_WindowRounding,   6.0f);
            PushVar(ImGuiStyleVar_ChildRounding,    5.0f);
            PushVar(ImGuiStyleVar_FrameRounding,    4.0f);
            PushVar(ImGuiStyleVar_TabRounding,      4.0f);
            PushVar(ImGuiStyleVar_GrabRounding,     3.0f);
            PushVar(ImGuiStyleVar_PopupRounding,    5.0f);
            PushVar(ImGuiStyleVar_WindowBorderSize, 1.2f);
            PushVar(ImGuiStyleVar_ChildBorderSize,  1.0f);
            PushVar(ImGuiStyleVar_WindowPadding,    ImVec2(12.0f, 10.0f));
            PushVar(ImGuiStyleVar_FramePadding,     ImVec2(8.0f, 5.0f));
            PushVar(ImGuiStyleVar_ItemSpacing,      ImVec2(8.0f, 6.0f));
        }

        ~ScopedSoWTheme()
        {
            if (varsPushed > 0)
                ImGui::PopStyleVar(varsPushed);
            if (colorsPushed > 0)
                ImGui::PopStyleColor(colorsPushed);
        }

        ScopedSoWTheme(const ScopedSoWTheme&) = delete;
        ScopedSoWTheme& operator=(const ScopedSoWTheme&) = delete;
    };

    // -------------------------------------------------------------------------
    // Scalable Boss Roster Table (add future bosses here in 1 line!)
    // -------------------------------------------------------------------------
    struct BossMeta
    {
        Mod::BossPreset preset;
        const char* shortName;
        const char* subtitle;
        const char* convertLabel;
        const char* faction;
        int voiceOwnerIndex;
        int bundleIndex;
    };

    constexpr const char* kFactions[] = {
        "Ringwraiths",
        "Dark Lords & Maiar",
        "Gondor & Lithlad",
    };

    constexpr BossMeta kBosses[] = {
        { Mod::BossPreset::WitchKing,     "Witch-king of Angmar", "Ringwraith Leader / Mace",       "Convert to Witch-king of Angmar",        "Ringwraiths",        1, 1 },
        { Mod::BossPreset::Isildur,       "Isildur",              "Permanent Warform / Raise Slam", "Convert to Isildur (Nazgul)",            "Ringwraiths",        2, 2 },
        { Mod::BossPreset::NazgulSisters, "Nazgul Sisters",       "Twin Bosses / 2-in-1 Kusarigama","Convert to Nazgul Sisters (2-in-1)",     "Ringwraiths",        3, 3 },
        { Mod::BossPreset::Suladan,       "Suladan",              "Head-Exploder / Curse Dome",     "Convert to Suladan (Nazgul)",            "Ringwraiths",        4, 4 },
        { Mod::BossPreset::Hammerhand,    "Helm Hammerhand",      "War Hammer / Drake & Ghuls",     "Convert to Helm Hammerhand (Nazgul)",    "Ringwraiths",        5, 5 },
        { Mod::BossPreset::TarGoroth,     "Tar-Goroth (Balrog)",  "75k HP / Fireball & Whip",       "Convert to Tar-Goroth (Balrog)",         "Dark Lords & Maiar", 0, 0 },
        { Mod::BossPreset::SauronWar,     "Sauron (War Form)",    "70k HP / Flanged Mace & Fire",   "Convert to Sauron (War Form)",           "Dark Lords & Maiar", 6, 6 },
        { Mod::BossPreset::Annatar,       "Annatar (Fair Form)",  "Lord of Gifts / Fire Ring AoE",  "Convert to Annatar (Fair Form)",         "Dark Lords & Maiar", 7, 7 },
        { Mod::BossPreset::Baranor,       "Baranor",              "100k HP / Executions, Bomb & Crossbow", "Convert to Baranor (Gondor)",   "Gondor & Lithlad",   8, 8 },
        { Mod::BossPreset::Idril,         "Idril",                "90k HP / Agile Sword, Fire Bomb & Executions","Convert to Idril (Gondor)",     "Gondor & Lithlad",   9, 9 },
        { Mod::BossPreset::Castamir,      "General Castamir",     "135k HP / Tank Commander, Sword & Executions","Convert to General Castamir",  "Gondor & Lithlad",  10, 10 },
    };

    const BossMeta& FindBossMeta(int presetIdx)
    {
        for (const auto& b : kBosses)
        {
            if (static_cast<int>(b.preset) == presetIdx)
                return b;
        }
        return kBosses[0];
    }

    struct BundleRowInfo
    {
        const char* label;
        bool bodyLoaded;
        bool hasWeapon;
        bool weaponLoaded;
        const char* weaponLabel;
    };

    BundleRowInfo GetBundleRow(int bundleIndex, const Mod::BundleStatus& bs)
    {
        switch (bundleIndex)
        {
        case 0:  return { "Tar-Goroth (Balrog)",  bs.balrogLoaded,    true,  bs.whipLoaded,        "1H_Whip" };
        case 1:  return { "Witch-king of Angmar", bs.witchKingLoaded, true,  bs.wkMaceLoaded,      "1HB_WitchKing" };
        case 2:  return { "Isildur",              bs.isildurLoaded,   true,  bs.isSwordLoaded,     "1HS_Isildur" };
        case 3:  return { "Nazgul Sisters",       bs.sistersLoaded,   true,  bs.sickleChainLoaded, "Kusarigama" };
        case 4:  return { "Suladan",              bs.suladanLoaded,   true,  bs.sulSwordLoaded,    "1HS_Suladan" };
        case 5:  return { "Helm Hammerhand",      bs.helmLoaded,      true,  bs.helmHammerLoaded,  "1HB_WarHammer" };
        case 6:  return { "Sauron (War Form)",    bs.sauronWarLoaded, true,  bs.sauronMaceLoaded,  "1HB_FlangedMace" };
        case 7:  return { "Annatar (Fair Form)",  bs.annatarLoaded,   false, true,                 "" };
        case 8:  return { "Baranor",              bs.baranorLoaded,   false, true,                 "" };
        case 9:  return { "Idril",                bs.idrilLoaded,     false, true,                 "" };
        case 10: return { "General Castamir",     bs.castamirLoaded,  false, true,                 "" };
        default: return { "Unknown",              false,              false, false,                "" };
        }
    }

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

    void SectionHeader(const char* title)
    {
        ImGui::TextColored(ColGoldBright, "%s", title);
        ImGui::Separator();
    }

    // Auto-sizing card using ChannelsSplit(2) + BeginGroup + 1-column fixed table.
    // Avoids ImGui 1.89.9 BeginChild(id, {0,0}, true) expanding to full parent height.
    struct CardFrame
    {
        ImVec2 startPos{ 0.0f, 0.0f };
        float cardW = 0.0f;
        bool open = false;
    };

    CardFrame BeginCard(const char* id)
    {
        CardFrame frame{};
        const ImVec2 avail = ImGui::GetContentRegionAvail();
        const float cardW = (avail.x > 100.0f) ? avail.x : 100.0f;
        const float innerW = (cardW > kCardPadX * 2.0f + 40.0f) ? (cardW - kCardPadX * 2.0f) : 40.0f;
        frame.startPos = ImGui::GetCursorScreenPos();
        frame.cardW = cardW;

        ImDrawList* dl = ImGui::GetWindowDrawList();
        dl->ChannelsSplit(2);
        dl->ChannelsSetCurrent(1);

        ImGui::SetCursorScreenPos(ImVec2(frame.startPos.x + kCardPadX, frame.startPos.y + kCardPadY));
        ImGui::BeginGroup();

        const ImGuiTableFlags tblFlags =
            ImGuiTableFlags_SizingFixedFit |
            ImGuiTableFlags_NoHostExtendX |
            ImGuiTableFlags_NoBordersInBody |
            ImGuiTableFlags_NoPadOuterX |
            ImGuiTableFlags_NoPadInnerX;

        if (ImGui::BeginTable(id, 1, tblFlags, ImVec2(innerW, 0.0f)))
        {
            ImGui::TableSetupColumn("##cardcol", ImGuiTableColumnFlags_WidthFixed, innerW);
            ImGui::TableNextRow();
            ImGui::TableNextColumn();
            frame.open = true;
        }
        return frame;
    }

    void EndCard(const CardFrame& frame)
    {
        if (frame.open)
            ImGui::EndTable();
        ImGui::EndGroup();

        const ImVec2 groupMax = ImGui::GetItemRectMax();
        const float cardBottom = groupMax.y + kCardPadY;
        const ImVec2 rectMin = frame.startPos;
        const ImVec2 rectMax(frame.startPos.x + frame.cardW, cardBottom);

        ImDrawList* dl = ImGui::GetWindowDrawList();
        dl->ChannelsSetCurrent(0);
        dl->AddRectFilled(rectMin, rectMax, ImGui::ColorConvertFloat4ToU32(ColCardBg), 5.0f);
        dl->AddRect(rectMin, rectMax, ImGui::ColorConvertFloat4ToU32(ColBorderBronze), 5.0f, 0, 1.0f);
        dl->ChannelsMerge();

        // Advance cursor & update window scroll extents safely (zero ImGui asserts)
        ImGui::SetCursorScreenPos(ImVec2(frame.startPos.x, cardBottom));
        ImGui::Dummy(ImVec2(frame.cardW, 0.0f));
    }

    bool DrawBossCard(const BossMeta& meta, bool selected, bool ready)
    {
        const float cardHeight = 46.0f;
        const ImVec2 avail = ImGui::GetContentRegionAvail();
        const ImVec2 pos = ImGui::GetCursorScreenPos();
        const ImVec2 size = ImVec2((avail.x > 60.0f) ? avail.x : 180.0f, cardHeight);

        ImGui::PushID(static_cast<int>(meta.preset));
        const bool clicked = ImGui::InvisibleButton("##bosscard", size);
        const bool hovered = ImGui::IsItemHovered();

        ImDrawList* dl = ImGui::GetWindowDrawList();
        const ImVec2 pMax(pos.x + size.x, pos.y + size.y);
        const ImU32 fillCol = selected ? ColU32CardSelected : (hovered ? ColU32CardHover : ColU32CardIdle);
        const ImU32 borderCol = selected ? ColU32BorderSelected : (hovered ? ColU32BorderHover : ColU32BorderIdle);

        dl->AddRectFilled(pos, pMax, fillCol, 5.0f);
        dl->AddRect(pos, pMax, borderCol, 5.0f, 0, selected ? 1.8f : 1.0f);

        // Subtle left gold bar when selected
        if (selected)
            dl->AddRectFilled(ImVec2(pos.x + 1.0f, pos.y + 4.0f), ImVec2(pos.x + 4.5f, pMax.y - 4.0f), ColU32BorderSelected, 2.0f);

        // Readiness indicator dot on top-right
        dl->AddCircleFilled(ImVec2(pMax.x - 11.0f, pos.y + 13.0f), 4.0f, ready ? ColU32DotOk : ColU32DotWait);

        // Title + Subtitle
        const float textX = pos.x + 11.0f;
        dl->AddText(ImVec2(textX, pos.y + 7.0f), ImGui::ColorConvertFloat4ToU32(selected ? ColGoldBright : ColTextWarm), meta.shortName);
        dl->AddText(ImVec2(textX, pos.y + 25.0f), ImGui::ColorConvertFloat4ToU32(ColTextMuted), meta.subtitle);

        ImGui::PopID();
        return clicked;
    }

    void RenderTabCaptains(const Mod::TargetSummary& summary, int& presetIdx)
    {
        // Card 1: Target & Level
        const CardFrame cardTarget = BeginCard("##card_target");
        if (cardTarget.open)
        {
            SectionHeader("TARGET & LEVEL");
            if (ImGui::Button("Capture Selected Captain"))
                Mod::CaptureCurrentCaptain();
            ImGui::SameLine();
            if (summary.valid)
                ImGui::TextColored(ColStatusOk, "[CAPTURED]");
            else
                ImGui::TextDisabled("[NO TARGET]");

            if (Mod::GetLiveCaptain() == 0 && !summary.valid)
                ImGui::TextDisabled("Open a captain's Details screen in the Army menu, then click Capture.");

            if (summary.valid)
            {
                const std::string cleanName = SanitizeAsciiLabel(summary.name);
                ImGui::Text("Name: %s  |  Model: %s  |  Lv %d",
                    cleanName.empty() ? "(unnamed)" : cleanName.c_str(),
                    summary.characterName.empty() ? "?" : summary.characterName.c_str(),
                    summary.level);
                ImGui::TextColored(ColTextMuted, "Ally: %s  |  Bodyguard: %s  |  Spawned: %s",
                    summary.isFollower ? "yes" : "no",
                    summary.isBodyguard ? "yes" : "no",
                    summary.spawned ? "YES (move away/despawn)" : "no");
                if (summary.isOverlord)
                    ImGui::TextColored(ColStatusRed, "WARNING: Target is Overlord. Never set Bosses as online Overlords!");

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
                ImGui::SetNextItemWidth(132.0f);
                ImGui::InputInt("##NivelBossCaptain", &s_targetLevel, 1, 5);
                s_targetLevel = std::clamp(s_targetLevel, 1, 85);
                ImGui::SameLine();
                if (ImGui::Button("Apply"))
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
        }
        EndCard(cardTarget);

        ImGui::Spacing();

        // Card 2: Scalable Boss Roster (2-column cards grouped by faction)
        const CardFrame cardRoster = BeginCard("##card_roster");
        if (cardRoster.open)
        {
            SectionHeader("BOSS ROSTER");
            for (const char* faction : kFactions)
            {
                ImGui::TextColored(ColTextMuted, "%s", faction);
                const std::string tblId = std::string("##roster_") + faction;
                if (ImGui::BeginTable(tblId.c_str(), 2, ImGuiTableFlags_SizingStretchSame))
                {
                    for (const auto& boss : kBosses)
                    {
                        if (std::string(boss.faction) != faction)
                            continue;
                        ImGui::TableNextColumn();
                        const bool isSelected = (presetIdx == static_cast<int>(boss.preset));
                        const bool isReady = Mod::IsBossPresetReady(boss.preset);
                        if (DrawBossCard(boss, isSelected, isReady))
                            presetIdx = static_cast<int>(boss.preset);
                    }
                    ImGui::EndTable();
                }
                ImGui::Spacing();
            }
        }
        EndCard(cardRoster);

        ImGui::Spacing();

        // Card 3: Convert & Summon
        const BossMeta& active = FindBossMeta(presetIdx);
        const bool ready = Mod::IsBossPresetReady(active.preset);
        const CardFrame cardConvert = BeginCard("##card_convert");
        if (cardConvert.open)
        {
            SectionHeader("CONVERT & SUMMON");
            ImGui::Checkbox("Make Follower (Ally)", &g_makeFollower);
            ImGui::SameLine();
            ImGui::Checkbox("Assign as Bodyguard (if Captain)", &g_makeBodyguard);

            if (!ready)
                ImGui::TextColored(ColStatusAmber, "Waiting for %s records to resolve...", active.shortName);

            ImGui::PushStyleColor(ImGuiCol_Button,        ColGoldDeep);
            ImGui::PushStyleColor(ImGuiCol_ButtonHovered, ColGold);
            ImGui::PushStyleColor(ImGuiCol_ButtonActive,  ColGoldBright);
            ImGui::PushStyleColor(ImGuiCol_Text,          ColInkDark);
            if (ImGui::Button(active.convertLabel, ImVec2(-1.0f, 34.0f)))
                Mod::ConvertTargetToSelectedBoss(g_makeFollower, g_makeBodyguard, false);
            ImGui::PopStyleColor(4);

            if (ImGui::Button("Summon Boss / Bodyguard Now (Open World)", ImVec2(-1.0f, 0.0f)))
                Mod::SummonActiveBossNow();
        }
        EndCard(cardConvert);

        // Always-visible footer feedback
        if (!summary.lastAction.empty())
        {
            ImGui::Spacing();
            ImGui::TextColored(ColGoldAccent, "Result:");
            ImGui::SameLine();
            ImGui::TextWrapped("%s", SanitizeAsciiLabel(summary.lastAction).c_str());
        }
    }

    void RenderTabVoices()
    {
        const CardFrame cardMaster = BeginCard("##card_voice_master");
        if (cardMaster.open)
        {
            SectionHeader("MASTER VOICE CONTROL");
            if (ImGui::Checkbox("Mute All Mod Boss Voices", &Settings::muteAllBossVoices))
            {
                Settings::SaveSettings();
                Mod::SyncVoiceMuteFlags();
            }
            ImGui::SameLine();
            const int mutedIndivCount = Mod::GetMutedVoiceCount();
            if (Settings::muteAllBossVoices)
                ImGui::TextColored(ColStatusRed, "[ALL MUTED | blocked=%u]", Mod::GetVoiceMuteBlockedCount());
            else if (mutedIndivCount > 0)
                ImGui::TextColored(ColStatusAmber, "[PARTIAL %d/11 | blocked=%u]", mutedIndivCount, Mod::GetVoiceMuteBlockedCount());
            else
                ImGui::TextColored(ColTextMuted, "[OFF | blocked=%u]", Mod::GetVoiceMuteBlockedCount());

            if (Settings::muteAllBossVoices)
                ImGui::TextColored(ColStatusAmber, "Master mute is ON (all 11 bosses silenced). Uncheck above to use individual toggles.");
            else
                ImGui::TextDisabled("Individual toggles mute each boss independently (all 11 bosses active).");
        }
        EndCard(cardMaster);

        ImGui::Spacing();

        const CardFrame cardPerBoss = BeginCard("##card_voice_perboss");
        if (cardPerBoss.open)
        {
            SectionHeader("PER-BOSS VOICE MUTE");
            for (const char* faction : kFactions)
            {
                ImGui::TextColored(ColTextMuted, "%s", faction);
                const std::string tblId = std::string("##voices_") + faction;
                if (ImGui::BeginTable(tblId.c_str(), 2, ImGuiTableFlags_SizingStretchSame))
                {
                    for (const auto& boss : kBosses)
                    {
                        if (std::string(boss.faction) != faction)
                            continue;
                        if (boss.voiceOwnerIndex < 0 || boss.voiceOwnerIndex >= 11)
                            continue;
                        ImGui::TableNextColumn();
                        if (ImGui::Checkbox(boss.shortName, &Settings::muteBossVoice[boss.voiceOwnerIndex]))
                        {
                            Settings::SaveSettings();
                            Mod::SyncVoiceMuteFlags();
                        }
                    }
                    ImGui::EndTable();
                }
                ImGui::Spacing();
            }
        }
        EndCard(cardPerBoss);
    }

    void RenderTabOptions()
    {
        const CardFrame cardLeash = BeginCard("##card_leash");
        if (cardLeash.open)
        {
            SectionHeader("SIEGE / CONQUEST AUTO-LEASH");
            if (ImGui::Checkbox("Auto-Leash Bosses to Player", &Settings::autoTeleportEnabled))
                Settings::SaveSettings();
            ImGui::SameLine();
            if (Settings::autoTeleportEnabled)
                ImGui::TextColored(ColStatusOk, "[ON]");
            else
                ImGui::TextColored(ColTextMuted, "[OFF]");
            ImGui::TextDisabled("Disabling only pauses teleport (Spawn Online, Twin2, AI-TGT & Voices stay active).");

            if (Settings::autoTeleportEnabled)
            {
                ImGui::Indent(12.0f);
                if (ImGui::Checkbox("Include Humans (Baranor, Idril & Castamir)", &Settings::leashHumans))
                    Settings::SaveSettings();
                if (ImGui::Checkbox("Include Balrog", &Settings::leashBalrog))
                    Settings::SaveSettings();
                ImGui::SetNextItemWidth(210.0f);
                if (ImGui::SliderInt("Max Distance (m)", &Settings::autoTeleportMaxDistMeters, 15, 40))
                    Settings::SaveSettings();
                if (ImGui::Checkbox("Override: Force Leash Outside Siege Too", &Settings::forceSiegeLeash))
                    Settings::SaveSettings();
                if (Settings::forceSiegeLeash)
                    ImGui::TextColored(ColStatusAmber, "Leash Status: FORCED ALLIES (Open World Override)");
                else if (Mod::IsSiegeModeActive())
                    ImGui::TextColored(ColStatusOk, "Leash Status: ACTIVE (Siege/Conquest Detected)");
                else
                    ImGui::TextColored(ColTextMuted, "Leash Status: Standby (Bodyguard only outside Siege)");
                ImGui::Unindent(12.0f);
            }
        }
        EndCard(cardLeash);

        ImGui::Spacing();

        const CardFrame cardUtils = BeginCard("##card_utils");
        if (cardUtils.open)
        {
            SectionHeader("CAPTAIN UTILITIES");
            if (ImGui::Button("Save Target as Template"))
                Mod::SaveTargetAsTemplate();
            ImGui::SameLine();
            if (ImGui::Button("Clone Template to Target"))
                Mod::CloneTemplateToTarget(g_makeFollower, g_makeBodyguard, false);
            if (ImGui::Button("Fix Garrison Trait-Lock (Selected Follower)", ImVec2(-1.0f, 0.0f)))
                Mod::RequestGarrisonTraitLockFix();
            const std::string tplText = SanitizeAsciiLabel(Mod::GetTemplateSummary());
            ImGui::TextColored(ColTextMuted, "Template:");
            ImGui::SameLine();
            ImGui::TextWrapped("%s", tplText.c_str());
        }
        EndCard(cardUtils);

        ImGui::Spacing();

        const CardFrame cardIface = BeginCard("##card_interface");
        if (cardIface.open)
        {
            SectionHeader("INTERFACE");
            static const char* kHotkeyNames[] = {
                "Insert",
                "Home",
                "End",
                "F8",
                "F9",
                "] (Right Bracket)",
                "\\ (Backslash)"
            };
            ImGui::SetNextItemWidth(210.0f);
            if (ImGui::Combo("Standalone Window Hotkey", &Settings::hotkeyIndex, kHotkeyNames, IM_ARRAYSIZE(kHotkeyNames)))
                Settings::SaveSettings();
            ImGui::TextDisabled("Press %s to toggle this window directly (or F10 -> Captain Forms -> Captains).", Settings::GetHotkeyLabel());
        }
        EndCard(cardIface);
    }

    void RenderTabStatus(const Mod::TargetSummary& summary)
    {
        const CardFrame cardTel = BeginCard("##card_telemetry");
        if (cardTel.open)
        {
            SectionHeader("PLUGIN & TARGET TELEMETRY");
            ImGui::TextWrapped("Status: %s", Mod::GetStatus());
            const std::string tplText = SanitizeAsciiLabel(Mod::GetTemplateSummary());
            ImGui::TextWrapped("Template: %s", tplText.c_str());
            if (!summary.lastAction.empty())
                ImGui::TextWrapped("Last Result: %s", SanitizeAsciiLabel(summary.lastAction).c_str());
            ImGui::Separator();
            if (summary.valid)
            {
                const std::string cleanName = SanitizeAsciiLabel(summary.name);
                ImGui::Text("Name: %s | Model: %s | Lv %d",
                    cleanName.empty() ? "(unnamed)" : cleanName.c_str(),
                    summary.characterName.empty() ? "?" : summary.characterName.c_str(),
                    summary.level);
                ImGui::Text("Slot: %s | Follower: %s | Bodyguard: %s (%d)",
                    summary.rowName.empty() ? "?" : summary.rowName.c_str(),
                    summary.isFollower ? "yes" : "no",
                    summary.isBodyguard ? "yes" : "no",
                    summary.bodyguardSlot);
                ImGui::Text("Spawned: %s | Role: %s | Tribe: %s",
                    summary.spawned ? "YES" : "no",
                    summary.roleName.empty() ? "?" : summary.roleName.c_str(),
                    summary.tribeName.empty() ? "?" : summary.tribeName.c_str());
            }
            else
            {
                ImGui::TextDisabled("No captain captured yet.");
            }
        }
        EndCard(cardTel);

        ImGui::Spacing();

        const CardFrame cardBundles = BeginCard("##card_bundles");
        if (cardBundles.open)
        {
            SectionHeader("LOADED BOSS BUNDLES (RAM)");
            const Mod::BundleStatus bs = Mod::GetAllBundleStatus();
            if (ImGui::BeginTable("##bundles_tbl", 2, ImGuiTableFlags_RowBg | ImGuiTableFlags_BordersInnerH | ImGuiTableFlags_SizingStretchProp))
            {
                ImGui::TableSetupColumn("Boss", ImGuiTableColumnFlags_WidthStretch, 0.48f);
                ImGui::TableSetupColumn("Bundle / Weapon Status", ImGuiTableColumnFlags_WidthStretch, 0.52f);
                ImGui::TableHeadersRow();
                for (const auto& boss : kBosses)
                {
                    const BundleRowInfo row = GetBundleRow(boss.bundleIndex, bs);
                    ImGui::TableNextRow();
                    ImGui::TableNextColumn();
                    ImGui::TextUnformatted(row.label);
                    ImGui::TableNextColumn();
                    ImGui::TextColored(row.bodyLoaded ? ColStatusOk : ColStatusAmber,
                        row.bodyLoaded ? "Body: OK" : "Body: LOADING");
                    if (row.hasWeapon)
                    {
                        ImGui::SameLine();
                        ImGui::TextColored(ColTextMuted, "|");
                        ImGui::SameLine();
                        ImGui::TextColored(row.weaponLoaded ? ColStatusOk : ColStatusAmber,
                            "%s: %s", row.weaponLabel, row.weaponLoaded ? "OK" : "LOADING");
                    }
                }
                ImGui::EndTable();
            }
        }
        EndCard(cardBundles);
    }

    void RenderSettingsBody()
    {
        const auto summary = Mod::GetTargetSummary();
        int& presetIdx = Mod::SelectedBossPreset();

        if (ImGui::BeginTabBar("CaptainFormsTabs", ImGuiTabBarFlags_FittingPolicyScroll))
        {
            if (ImGui::BeginTabItem("Captains"))
            {
                ImGui::Spacing();
                RenderTabCaptains(summary, presetIdx);
                ImGui::EndTabItem();
            }
            if (ImGui::BeginTabItem("Voices"))
            {
                ImGui::Spacing();
                RenderTabVoices();
                ImGui::EndTabItem();
            }
            if (ImGui::BeginTabItem("Options"))
            {
                ImGui::Spacing();
                RenderTabOptions();
                ImGui::EndTabItem();
            }
            if (ImGui::BeginTabItem("Status"))
            {
                ImGui::Spacing();
                RenderTabStatus(summary);
                ImGui::EndTabItem();
            }
            ImGui::EndTabBar();
        }
    }
}

void Menu::ShowSettings()
{
    ScopedSoWTheme theme;
    RenderSettingsBody();
}

void Menu::Shutdown()
{
    g_standaloneOpen.store(false, std::memory_order_release);
    ReleasePauseIfOwned();
    RestoreWndProc();
    ClearImGuiInputState();
}

void Menu::DrawOverlay()
{
    Mod::TickPeriodicProtections();

    const bool keyDown = (GetAsyncKeyState(Settings::GetHotkeyVK()) & 0x8000) != 0;
    const bool newlyPressed = keyDown && !g_wasHotkeyDown;
    g_wasHotkeyDown = keyDown;

    HWND gameHwnd = FindGameWindow();
    const bool gameFocused = gameHwnd && (GetForegroundWindow() == gameHwnd);

    auto* menuApi = ModLoader::MenuAPI::GetSingleton();
    const bool f10Open = menuApi ? menuApi->IsMenuOpen() : false;

    const bool wasOpen = g_standaloneOpen.load(std::memory_order_acquire);
    if (newlyPressed && gameFocused && !f10Open)
        g_standaloneOpen.store(!wasOpen, std::memory_order_release);

    const bool isOpen = g_standaloneOpen.load(std::memory_order_acquire);

    if (!isOpen || f10Open || !gameFocused)
    {
        AcquirePauseIfNeeded(false);
        if (g_droveCursor)
            ClearImGuiInputState();
        return;
    }

    // Active F8 window with focused game & F10 closed: ensure WndProc filter + safe pause
    EnsureWndProcInstalled(gameHwnd);
    AcquirePauseIfNeeded(true);

    ImGuiIO& io = ImGui::GetIO();
    io.MouseDrawCursor = true;
    g_droveCursor = true;

    POINT pt{};
    if (GetCursorPos(&pt) && ScreenToClient(gameHwnd, &pt))
        io.AddMousePosEvent(static_cast<float>(pt.x), static_cast<float>(pt.y));

    // Fallback polling only if WndProc subclass somehow failed to install
    if (!g_wndProcInstalled.load(std::memory_order_acquire))
    {
        io.AddMouseButtonEvent(0, (GetAsyncKeyState(VK_LBUTTON) & 0x8000) != 0);
        io.AddMouseButtonEvent(1, (GetAsyncKeyState(VK_RBUTTON) & 0x8000) != 0);
    }

    // Responsive initial size (~640x600 at 1080p, gently scaled on 1440p / 4K)
    const float dispW = (io.DisplaySize.x > 640.0f) ? io.DisplaySize.x : 1920.0f;
    const float dispH = (io.DisplaySize.y > 480.0f) ? io.DisplaySize.y : 1080.0f;
    const float scale = std::clamp(dispH / 1080.0f, 0.90f, 1.55f);
    const float initW = std::clamp(640.0f * scale, 560.0f, dispW * 0.85f);
    const float initH = std::clamp(600.0f * scale, 480.0f, dispH * 0.88f);

    ScopedSoWTheme theme;
    ImGui::SetNextWindowSize(ImVec2(initW, initH), ImGuiCond_FirstUseEver);
    ImGui::SetNextWindowSizeConstraints(ImVec2(560.0f, 480.0f), ImVec2(1150.0f, 960.0f));

    bool openLocal = true;
    char titleBuf[160]{};
    std::snprintf(titleBuf, sizeof(titleBuf), "Captain Forms v0.14.20  |  Boss Captains [%s]###CaptainFormsStandalone", Settings::GetHotkeyLabel());
    if (ImGui::Begin(titleBuf, &openLocal))
        RenderSettingsBody();
    ImGui::End();

    if (!openLocal)
    {
        g_standaloneOpen.store(false, std::memory_order_release);
        AcquirePauseIfNeeded(false);
        ClearImGuiInputState();
    }
}

void Menu::ShowImGuiDemoWindow()
{
}
