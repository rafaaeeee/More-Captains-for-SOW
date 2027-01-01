#pragma once

#include "framework.h"

namespace Settings
{
	extern int hotkeyIndex; // 0=Insert, 1=Home, 2=End, 3=F8, 4=F9, 5=], 6=backslash
	extern bool autoTeleportEnabled;
	extern bool leashHumans;
	extern bool leashBalrog;
	extern int autoTeleportMaxDistMeters; // 15..40 m (default 28 m)
	extern bool forceSiegeLeash;
	extern bool muteAllBossVoices;
	extern bool muteBossVoice[11]; // 0=Balrog, 1=WitchKing, 2=Isildur, 3=Sisters, 4=Suladan, 5=Helm, 6=SauronWar, 7=Annatar, 8=Baranor, 9=Idril, 10=Castamir

	int GetHotkeyVK();
	const char* GetHotkeyLabel();
	void ReadSettings();
	void SetDefaultSettings();
	void SaveSettings();
}
