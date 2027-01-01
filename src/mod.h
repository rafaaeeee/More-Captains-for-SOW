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
		Hammerhand = 5,
		SauronWar = 6,
		Annatar = 7,
		Baranor = 8,
		Idril = 9,
		Castamir = 10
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
		bool sauronWarLoaded{};
		bool sauronMaceLoaded{};
		bool annatarLoaded{};
		bool baranorLoaded{};
		bool idrilLoaded{};
		bool castamirLoaded{};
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
		bool sauronWarBundleLoaded{};
		bool sauronMaceBundleLoaded{};
		bool annatarBundleLoaded{};
		bool baranorBundleLoaded{};
		bool idrilBundleLoaded{};
		bool castamirBundleLoaded{};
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
	int GetMutedVoiceCount();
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
	bool IsSauronWarReady();
	bool IsAnnatarReady();
	bool IsBaranorReady();
	bool IsIdrilReady();
	bool IsCastamirReady();
	bool IsBossPresetReady(BossPreset preset);
	bool ConvertTargetToTarGoroth(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe = false);
	bool ConvertTargetToWitchKing(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe = false);
	bool ConvertTargetToIsildur(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe = false);
	bool ConvertTargetToNazgulSisters(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe = false);
	bool ConvertTargetToSuladan(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe = false);
	bool ConvertTargetToHelm(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe = false);
	bool ConvertTargetToSauronWar(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe = false);
	bool ConvertTargetToAnnatar(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe = false);
	bool ConvertTargetToBaranor(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe = false);
	bool ConvertTargetToIdril(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe = false);
	bool ConvertTargetToCastamir(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe = false);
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
