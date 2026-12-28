#pragma once

#include "framework.h"
#include <cstdint>
#include <string>
#include <utility>
#include <vector>

namespace Mod
{
	using Address = std::uintptr_t;

	enum class BossPreset : int
	{
		TarGoroth = 0,
		WitchKing = 1,
		Isildur = 2,
		NazgulSisters = 3,
		Suladan = 4,
		Hammerhand = 5
	};

	enum class LookSlot
	{
		BaseModel,
		BodyModel,
		HeadModel,
		HairModel,
		WeaponLeft,
		WeaponLeftAppearance
	};

	struct ClassChoice
	{
		std::string name;
		Address value{};
	};

	struct BundleStatus
	{
		bool balrogLoaded{};
		bool whipLoaded{};
		bool witchKingLoaded{};
		bool wkMaceLoaded{};
		bool isildurLoaded{};
		bool isSwordLoaded{};
		bool sistersLoaded{};
		bool sickleChainLoaded{};
		bool suladanLoaded{};
		bool sulSwordLoaded{};
		bool helmLoaded{};
		bool helmHammerLoaded{};
	};

	struct TargetSummary
	{
		bool valid{};
		bool alive{};
		bool spawned{};
		bool isOverlord{};
		bool isCaptainRow{};
		bool isFollower{};
		bool isBodyguard{};
		bool bundleLoaded{};
		bool whipBundleLoaded{};
		bool witchKingBundleLoaded{};
		bool wkMaceBundleLoaded{};
		bool isildurBundleLoaded{};
		bool isSwordBundleLoaded{};
		bool sistersBundleLoaded{};
		bool sickleChainBundleLoaded{};
		bool suladanBundleLoaded{};
		bool sulSwordBundleLoaded{};
		bool helmBundleLoaded{};
		bool helmHammerBundleLoaded{};
		int bodyguardSlot{ -1 };
		int level{};
		std::string name;
		std::string characterName;
		std::string rowName;
		std::string roleName;
		std::string tribeName;
		std::string lastAction;
	};

	void InitalizeMod();
	void DisableMod();
	void TickPeriodicProtections();
	bool IsSiegeModeActive();
	void SyncVoiceMuteFlags();
	bool IsAnyVoiceMuted();
	std::uint32_t GetVoiceMuteBlockedCount();

	Address GetLiveCaptain();
	Address GetTargetCaptain();
	const std::vector<std::pair<std::string, Address>>& GetClasses();
	const std::vector<std::pair<std::string, Address>>& GetLookCatalog(LookSlot slot);
	const char* GetStatus();
	void CaptureCurrentCaptain();
	bool ApplyClass(Address classEntry);
	bool ApplyLook(LookSlot slot, Address entry);
	bool RestoreCapturedLook();

	// Boss Captains conversion, preload & template cloning (Tar-Goroth + Witch-king + Isildur + Nazgul Sisters)
	TargetSummary GetTargetSummary();
	void GetBundleStatus(bool& balrogLoaded, bool& whipLoaded);
	BundleStatus GetAllBundleStatus();
	bool IsTarGorothReady();
	bool IsWitchKingReady();
	bool IsIsildurReady();
	bool IsNazgulSistersReady();
	bool IsSuladanReady();
	bool IsHelmReady();
	bool IsBossPresetReady(BossPreset preset);
	bool ConvertTargetToTarGoroth(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe = false);
	bool ConvertTargetToWitchKing(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe = false);
	bool ConvertTargetToIsildur(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe = false);
	bool ConvertTargetToNazgulSisters(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe = false);
	bool ConvertTargetToSuladan(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe = false);
	bool ConvertTargetToHelm(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe = false);
	bool ConvertTargetToSelectedBoss(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe = false);
	bool SetCaptainLevel(int newLevel);
	bool SaveTargetAsTemplate();
	bool HasSavedTemplate();
	std::string GetTemplateSummary();
	bool CloneTemplateToTarget(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe = false);
	bool SummonActiveBossNow();
	void RequestGarrisonTraitLockFix();

	int& SelectedBossPreset();
	int& SelectedClass();
	char* ClassFilter();
	int& SelectedLookSlot();
	int& SelectedLookEntry();
	char* LookFilter();
}
