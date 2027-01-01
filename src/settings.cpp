#include "settings.h"
#include <cstdio>
#include <string>

namespace
{
	constexpr int kHotkeyVKs[7] = {
		VK_INSERT,
		VK_HOME,
		VK_END,
		VK_F8,
		VK_F9,
		VK_OEM_6, // ]
		VK_OEM_5, // backslash
	};
	constexpr const char* kHotkeyLabels[7] = {
		"Insert",
		"Home",
		"End",
		"F8",
		"F9",
		"] (Right Bracket)",
		"\\ (Backslash)",
	};
	constexpr int kDefaultHotkeyIndex = 3; // F8
	constexpr bool kDefaultAutoTeleport = true;
	constexpr bool kDefaultLeashHumans = true;
	constexpr bool kDefaultLeashBalrog = true;
	constexpr int kDefaultAutoTeleportDistM = 28;
	constexpr bool kDefaultForceSiegeLeash = false;
	constexpr bool kDefaultMuteAllBossVoices = false;
	constexpr const char* kMuteVoiceKeys[11] = {
		"MuteVoiceBalrog",
		"MuteVoiceWitchKing",
		"MuteVoiceIsildur",
		"MuteVoiceSisters",
		"MuteVoiceSuladan",
		"MuteVoiceHelm",
		"MuteVoiceSauronWar",
		"MuteVoiceAnnatar",
		"MuteVoiceBaranor",
		"MuteVoiceIdril",
		"MuteVoiceCastamir",
	};

	std::string GetIniPath()
	{
		char buf[MAX_PATH]{};
		HMODULE hm = nullptr;
		GetModuleHandleExA(
			GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
			reinterpret_cast<LPCSTR>(&GetIniPath),
			&hm);
		if (hm && GetModuleFileNameA(hm, buf, MAX_PATH))
		{
			std::string path(buf);
			const auto dot = path.find_last_of('.');
			if (dot != std::string::npos)
				return path.substr(0, dot) + ".ini";
		}
		return "CaptainForms.ini";
	}
}

int Settings::hotkeyIndex = kDefaultHotkeyIndex;
bool Settings::autoTeleportEnabled = kDefaultAutoTeleport;
bool Settings::leashHumans = kDefaultLeashHumans;
bool Settings::leashBalrog = kDefaultLeashBalrog;
int Settings::autoTeleportMaxDistMeters = kDefaultAutoTeleportDistM;
bool Settings::forceSiegeLeash = kDefaultForceSiegeLeash;
bool Settings::muteAllBossVoices = kDefaultMuteAllBossVoices;
bool Settings::muteBossVoice[11] = { false, false, false, false, false, false, false, false, false, false, false };

int Settings::GetHotkeyVK()
{
	const int idx = (hotkeyIndex >= 0 && hotkeyIndex < 7) ? hotkeyIndex : kDefaultHotkeyIndex;
	return kHotkeyVKs[idx];
}

const char* Settings::GetHotkeyLabel()
{
	const int idx = (hotkeyIndex >= 0 && hotkeyIndex < 7) ? hotkeyIndex : kDefaultHotkeyIndex;
	return kHotkeyLabels[idx];
}

void Settings::ReadSettings()
{
	const std::string ini = GetIniPath();
	const int val = GetPrivateProfileIntA("CaptainForms", "HotkeyIndex", kDefaultHotkeyIndex, ini.c_str());
	hotkeyIndex = (val >= 0 && val < 7) ? val : kDefaultHotkeyIndex;

	const int tpEn = GetPrivateProfileIntA("CaptainForms", "AutoTeleportEnabled", kDefaultAutoTeleport ? 1 : 0, ini.c_str());
	autoTeleportEnabled = (tpEn != 0);

	const int lHum = GetPrivateProfileIntA("CaptainForms", "LeashHumans", kDefaultLeashHumans ? 1 : 0, ini.c_str());
	leashHumans = (lHum != 0);

	const int lBal = GetPrivateProfileIntA("CaptainForms", "LeashBalrog", kDefaultLeashBalrog ? 1 : 0, ini.c_str());
	leashBalrog = (lBal != 0);

	const int tpDist = GetPrivateProfileIntA("CaptainForms", "AutoTeleportMaxDistM", kDefaultAutoTeleportDistM, ini.c_str());
	autoTeleportMaxDistMeters = (tpDist >= 15 && tpDist <= 40) ? tpDist : kDefaultAutoTeleportDistM;

	const int forceSiege = GetPrivateProfileIntA("CaptainForms", "ForceSiegeLeash", kDefaultForceSiegeLeash ? 1 : 0, ini.c_str());
	forceSiegeLeash = (forceSiege != 0);

	const int muteAll = GetPrivateProfileIntA("CaptainForms", "MuteAllBossVoices", kDefaultMuteAllBossVoices ? 1 : 0, ini.c_str());
	muteAllBossVoices = (muteAll != 0);

	for (int i = 0; i < 11; ++i)
		muteBossVoice[i] = (GetPrivateProfileIntA("CaptainForms", kMuteVoiceKeys[i], 0, ini.c_str()) != 0);
}

void Settings::SetDefaultSettings()
{
	hotkeyIndex = kDefaultHotkeyIndex;
	autoTeleportEnabled = kDefaultAutoTeleport;
	leashHumans = kDefaultLeashHumans;
	leashBalrog = kDefaultLeashBalrog;
	autoTeleportMaxDistMeters = kDefaultAutoTeleportDistM;
	forceSiegeLeash = kDefaultForceSiegeLeash;
	muteAllBossVoices = kDefaultMuteAllBossVoices;
	for (int i = 0; i < 11; ++i)
		muteBossVoice[i] = false;
}

void Settings::SaveSettings()
{
	const std::string ini = GetIniPath();
	char buf[16]{};
	std::snprintf(buf, sizeof(buf), "%d", hotkeyIndex);
	WritePrivateProfileStringA("CaptainForms", "HotkeyIndex", buf, ini.c_str());

	std::snprintf(buf, sizeof(buf), "%d", autoTeleportEnabled ? 1 : 0);
	WritePrivateProfileStringA("CaptainForms", "AutoTeleportEnabled", buf, ini.c_str());

	std::snprintf(buf, sizeof(buf), "%d", leashHumans ? 1 : 0);
	WritePrivateProfileStringA("CaptainForms", "LeashHumans", buf, ini.c_str());

	std::snprintf(buf, sizeof(buf), "%d", leashBalrog ? 1 : 0);
	WritePrivateProfileStringA("CaptainForms", "LeashBalrog", buf, ini.c_str());

	std::snprintf(buf, sizeof(buf), "%d", autoTeleportMaxDistMeters);
	WritePrivateProfileStringA("CaptainForms", "AutoTeleportMaxDistM", buf, ini.c_str());

	std::snprintf(buf, sizeof(buf), "%d", forceSiegeLeash ? 1 : 0);
	WritePrivateProfileStringA("CaptainForms", "ForceSiegeLeash", buf, ini.c_str());

	std::snprintf(buf, sizeof(buf), "%d", muteAllBossVoices ? 1 : 0);
	WritePrivateProfileStringA("CaptainForms", "MuteAllBossVoices", buf, ini.c_str());

	for (int i = 0; i < 11; ++i)
	{
		std::snprintf(buf, sizeof(buf), "%d", muteBossVoice[i] ? 1 : 0);
		WritePrivateProfileStringA("CaptainForms", kMuteVoiceKeys[i], buf, ini.c_str());
	}
}
