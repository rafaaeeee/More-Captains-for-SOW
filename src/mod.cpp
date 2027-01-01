#include "mod.h"
#include "menu.h"
#include "settings.h"

#include <algorithm>
#include <array>
#include <atomic>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <intrin.h>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#ifndef SOW_RELEASE_QUIET
#define SOW_RELEASE_QUIET 1
#endif
#if SOW_RELEASE_QUIET
#define CF_LOG_VERBOSE(...) ((void)0)
#else
#define CF_LOG_VERBOSE(...) ModLoader::LogAPI::GetSingleton()->Log(__VA_ARGS__)
#endif

namespace Mod
{
    void RunMainThreadPeriodicTasks(std::uintptr_t playerHint = 0, const char* callerTag = "?");
}

namespace
{
    using Address = std::uintptr_t;

    struct CatalogItem
    {
        std::string name;
        Address value{};
    };

    struct Pattern
    {
        std::vector<std::uint8_t> bytes;
        std::string mask;
    };

    struct TraitSlot
    {
        Address picker;
        Address resolvedTrait;
        Address unlockedTrait;
        std::uint16_t flags;
        std::int16_t optionIndex;
    };
    static_assert(sizeof(TraitSlot) == 0x20, "TraitSlot must be 0x20 bytes");

    struct CaptainTemplate
    {
        bool valid{};
        Address sourceFactionMember{};
        Address characterRecord{};
        Address combatTreeRecord{};
        Address personalityRecord{};
        Address roleRecord{};
        Address tribeRecord{};
        Address rarityRecord{};
        std::uint32_t nameStringIdHash{};
        std::string displayName;
        std::vector<Address> traitPickers;
    };

    // Verified Steam v1.21 RVAs in ShadowOfWar.exe (image base + RVA)
    namespace Rva
    {
        constexpr Address SetName                 = 0x1BC6040; // void(__fastcall*)(void* fm, uint32_t strHash)
        constexpr Address SetMenaceLevel          = 0x035188C; // void(__fastcall*)(void* fm, uint32_t menaceLevelMinusOne)
        constexpr Address SetPersonality          = 0x1BC60A0; // void(__fastcall*)(void* fm, void* persRec)
        constexpr Address SetRoleCore             = 0x1BC63F8; // void(__fastcall*)(void* fm, void* roleRec)
        constexpr Address AddTraitPicker          = 0x07CD03C; // bool(__fastcall*)(void* fm, void* pickerRec)
        constexpr Address UpdateTraits            = 0x03528A0; // void(__fastcall*)(void* fm, uint8_t reason)
        constexpr Address DeactivateTraitSlot     = 0x0353454; // bool(__fastcall*)(void* fm, void* traitDef)
        constexpr Address EraseTraitSlot          = 0x07A7378; // bool(__fastcall*)(void* slotVec, uint32_t idx)
        constexpr Address RebuildDirect           = 0x1BC3AA8; // void(__fastcall*)(void* fm)
        constexpr Address SetSMCSlot              = 0x04C62EC; // bool(__fastcall*)(void* smc, uint32_t slot, void* piece, void* fm, void* charEntity)
        constexpr Address SMCCopy                 = 0x02EBA60; // void(__fastcall*)(void* dstSmc, void* srcSmc)
        constexpr Address GetArmyContext          = 0x018DE04; // void*(__fastcall*)(void* map, void* factionRec)
        constexpr Address RefreshArmySummaries    = 0x062EB14; // void(__fastcall*)(void* armyCtx, void* summaryCont)
        constexpr Address SetIsPlayerFollower     = 0x07D52B0; // void(__fastcall*)(void* fm, bool isFollower)
        constexpr Address SetPlayerBodyguard      = 0x0F88AF0; // bool(__fastcall*)(void* fm, uint32_t slot)
        constexpr Address ClearBodyguardInSlot    = 0x0F63620; // void(__fastcall*)(void* fs, void* factionRec, uint32_t slot)
        constexpr Address GetBodyguardSlot        = 0x0F87840; // int32_t(__fastcall*)(void* fm)
        constexpr Address IsBodyguardEligible     = 0x1BBBEBC; // bool(__fastcall*)(void* fm)
        constexpr Address FindFmInEvent           = 0x0596BC4; // void*(__fastcall*)(void* evt, void* fm)
        constexpr Address EventAllowsBodyguard    = 0x1BBD160; // bool(__fastcall*)()
        constexpr Address CanRowBeBodyguard       = 0x1BBBF8C; // bool(__fastcall*)(void* rowData)
        constexpr Address GetRowData              = 0x01E4F54; // void*(__fastcall*)(void* rowRec)
        constexpr Address CheckBodyguardCap       = 0x1B5B030; // bool(__fastcall*)(void* fs, void* factionRec)
        constexpr Address SetFlagBit              = 0x1156740; // void(__fastcall*)(void* fm, uint32_t bit, bool val)
        constexpr Address GetFlagBit              = 0x114B55C; // bool(__fastcall*)(void* fm, uint32_t bit)
        constexpr Address GetCharacterBundle      = 0x0166680; // void*(__fastcall*)(void* charModelRec)
        constexpr Address GetCharacterModel       = 0x016680C; // void*(__fastcall*)(void* aiTemplateRec)
        constexpr Address IsBundleLoaded          = 0x01665B4; // bool(__fastcall*)(void* bundleMgr, void* bundleRec)
        constexpr Address RequestBundleLoad       = 0x04B6204; // void(__fastcall*)(void* bundleMgr, void* bundleRec)
        constexpr Address SpawnGateCharBundleMgr  = 0x016652C; // bool(__fastcall*)(void* spawnerCtx, void* archetypeRec, void* logCtx)
        constexpr Address TrySummonSkill          = 0x03650B4; // bool(__fastcall*)(void* action, void* skillCtx, void* entity)
        constexpr Address SummonAction            = 0x07924F0; // bool(__fastcall*)(void* action, void* a2, void* a3)
        constexpr Address GetActionNpcSummon      = 0x0793444; // void*(__fastcall*)(void* actionField40)
        constexpr Address IsBodyguardNpcSummon    = 0x17A3A9C; // void*(__fastcall*)(void* npcSummonRec)
        constexpr Address PositionCopyFromObject  = 0x0180458; // float*(__fastcall*)(void* entity, float* outPosRot7)
        constexpr Address QueueFmSpawn            = 0x1A91360; // void*(__fastcall*)(void* queue, void* fm, void* posRot, void* nameStr, void* opt, uint32_t hash, uint8_t superJump)
        constexpr Address QueueFmSpawnExecute     = 0x1A927F8; // void*(__fastcall*)(void* req)
        constexpr Address DispatchAudioKey        = 0x02CEBB0; // void(__fastcall*)(void* audioHookSys, void* keyRec, uint32_t srcId, uint32_t tgtId)
        constexpr Address DispatchAudioKeyEntity  = 0x02CE234; // void(__fastcall*)(void* audioHookSys, void* keyRec, void* srcEntity, void* tgtEntity) [evtType=8]
        constexpr Address DispatchAudioKeyEvt9    = 0x0790BD0; // void(__fastcall*)(void* audioHookSys, void* keyRec, void* srcEntity, void* tgtEntity) [evtType=9 + direct 0x790C78]
        constexpr Address DispatchAudioKeyLua     = 0x07B096C; // void(__fastcall*)(void* audioHookSys, void* keyRec, void* srcEntity, void* tgtEntity) [evtType=1 Lua]
        constexpr Address EvalDialogEvent         = 0x054E700; // void*(__fastcall*)(void* mgr, void* dialogEntry, void* speakerCtx, uint32_t lastTimeOrId, uint8_t flag)
        constexpr Address IsDialogSuppressed      = 0x054EAD0; // bool(__fastcall*)(void* mgrOrCooldown, void* dialogRecOrData, void* speakerCtx, uint32_t lastTimeOrId)
        constexpr Address CharSetIsPlayerFollower = 0x0102F0C; // void(__fastcall*)(void* ch, bool isFollower) [verified disasm]
        constexpr Address NpcSetAlignment         = 0x07D2ED4; // void(__fastcall*)(void* npc, void* alignRec) [verified disasm]
        constexpr Address NpcActivateBrand        = 0x1A8A9A0; // void(__fastcall*)(void* npc) [verified disasm]
        constexpr Address NpcGetLeader            = 0x079FDB4; // void*(__fastcall*)(void* npc) [verified disasm]
        constexpr Address NpcSetCombatScriptedTarget = 0x1A8DC60; // void(__fastcall*)(void* npc, void* targetEnt, bool bHighPrio) [verified disasm]
        constexpr Address GetFmAITemplate         = 0x115F788; // void*(__fastcall*)(void* fm)
        constexpr Address GlobalGameManagerPtr    = 0x26FFAA8; // *(base + 0x26FFAA8) -> GM; *(GM + 0x6C68) -> FS
        constexpr Address GlobalGameClientShell   = 0x26FFAB0; // *(base + 0x26FFAB0) + 0x868 -> BundleMgr
        constexpr Address GlobalAISpawnManager    = 0x26FFBE8; // *(base + 0x26FFBE8) -> AISpawnMgr
        constexpr Address GlobalPlayerEntityBegin = 0x2A34C68; // *(base + 0x2A34C68) -> player entity vec begin
        constexpr Address GlobalPlayerEntityEnd   = 0x2A34C70; // *(base + 0x2A34C70) -> player entity vec end
        constexpr Address GameHeapAlloc           = 0x03DE238; // void*(__fastcall*)(std::size_t size)
        constexpr Address EquipBundleLoaderCtor   = 0x0400AB8; // void*(__fastcall*)(void* mem70, const std::uint8_t flags5[5], const void* equipWeaponData, const void* equipItemData, std::uint32_t unkInt, void* onLoadedCbPair, const void* unkModel, const void* renderId)
        constexpr Address LookupDynResInstance    = 0x0614C4C; // void*(__fastcall*)(void* mgr, const void* dynBundleDef)
        constexpr Address IsDynBundleResident     = 0x0614D3C; // bool(__fastcall*)(const void* dynResInst)
        constexpr Address AddInvItem              = 0x0355474; // bool(__fastcall*)(void* inv, void* fm, void* itemRec, std::uint8_t layer, void* smcStorage)
        constexpr Address HasPassiveInvItem       = 0x07D9234; // bool(__fastcall*)(void* inv, void* itemRec)
        constexpr Address GetRecordByName         = 0x06E5F8C; // void*(__fastcall*)(const char* name)
        constexpr Address SpawnCharacterFromFM    = 0x01045EC; // void*(__fastcall*)(void* spawnOwner, void* aiTemplate, void* fmArg, void* posRot, void* arg5)
        constexpr Address ShouldDamageByAlignment = 0x02EFE3C; // bool(__fastcall*)(void* victimCombatComp, void* attackerCharEntity, void* arg3, void* attackData)
        constexpr Address ApplyDamageInternal     = 0x02E4BE8; // void(__fastcall*)(void* victimCombatComp, void* dmgInfo) [chained if E9 already present]
        constexpr Address GetCombatAlignment      = 0x0190E80; // void*(__fastcall*)(void* combatComp)
        constexpr Address EndActiveAttack         = 0x02EA790; // void(__fastcall*)(void* combatObj, void* nextAtk)
        constexpr Address NpcTeleportDirect       = 0x07BA55C; // CPlayer::Teleport (do NOT call on AI)
        constexpr Address AiNpcTeleport           = 0x041B6B4; // CAICharacter::Teleport(npc, pos3, quat4, snapNav, f5, f6)
        constexpr Address ResolveSpawnFM          = 0x1B5C42C; // void*(__fastcall*)(void* fs, void* factionRec, void* slotFilter) (unhooked, direct read-only call)
        constexpr Address GetActiveMission        = 0x043D984; // void*(__fastcall*)(void* unusedNull)
        constexpr Address ResolveFmHandle         = 0x0170794; // void*(__fastcall*)(const void* fmHandle16)
        constexpr Address SpawnGateInner          = 0x01666F0; // bool(__fastcall*)(void* spawnerCtx, void* remappedArchRec, void* spawner160)
        constexpr Address SpawnerAssaultOrJob     = 0x1AC1390; // bool(__fastcall*)(void* spawnerCtx, void* a2, void* logCtx)
        constexpr Address GlobalFortAssaultMgr    = 0x26FFC08; // *(base + 0x26FFC08) + 0x48 -> FortAssaultMgr::GetEnabled()
        constexpr Address GetSlotLeader           = 0x0466510; // void*(__fastcall*)(void* fs, void* facRec, void* groupRec, void* slotRec)
        constexpr Address CheckEntry1C            = 0x07362F4; // bool(__fastcall*)(void* fs, void* facRec, void* slotRec) -> byte[entry+0x1C]==0
        constexpr Address Chk4F66D8               = 0x04F66D8; // bool(__fastcall*)(void* fs, void* facRec, void* fm)
        constexpr Address IsDeadBit2              = 0x114DFE8; // bool(__fastcall*)(void* fm) -> (flags508>>2)&1
        constexpr Address PlayerUpdate            = 0x1A8B3A8; // legacy vt+0x220 (refcount Begin pair with 0x1A8BC64, NOT 60Hz update!)
        constexpr Address PlayerCombatTick        = 0x0162560; // void(__fastcall*)(void* playerCombatComp) - called from CPlayerCharacter::Update @ 0x43BA8B
        constexpr Address SetMountCore            = 0x00F5E4C; // bool(__fastcall*)(void* thisObj, void* seat, void* rider, void* mount)
        constexpr Address GetMountAITemplate      = 0x04FC35C; // void*(__fastcall*)(void* fm) - scans fm+0x198..0x1A0 resolved traits
        constexpr Address SpawnMountForRider      = 0x1AA2414; // void*(__fastcall*)(void* riderEntity, void* mountAiTemplateRec)
        constexpr Address LookupLocalizedString   = 0x0471EF4; // const wchar_t*(__fastcall*)(uint32_t strHash)
        constexpr Address GlobalLocMgrPtr         = 0x2702000; // *(base + 0x2702000) -> LocMgr* (vtable+0x48 = GetStr)
        constexpr Address LocFallbackEmptyW       = 0x1F68570; // L"[ERROR: StringDatabase..." fallback when LocMgr==null
    }

    // Verified FactionMember (0x528 bytes) offsets
    namespace FmOffset
    {
        constexpr Address SpawnedChar       = 0x048;
        constexpr Address Inventory         = 0x050;
        constexpr Address Archetype168      = 0x168;
        constexpr Address NameStringHash    = 0x170;
        constexpr Address FactionRecord     = 0x178;
        constexpr Address CombatTreeRecord  = 0x188;
        constexpr Address PresetRecord      = 0x190;
        constexpr Address TraitSlotsBegin   = 0x1E0;
        constexpr Address TraitSlotsEnd     = 0x1E8;
        constexpr Address FactionRow        = 0x268;
        constexpr Address PersonalityRecord = 0x270;
        constexpr Address CharacterRecord   = 0x278;
        constexpr Address SMCStorage        = 0x2D8;
        constexpr Address MockMember        = 0x2E0;
        constexpr Address RoleRecord        = 0x318;
        constexpr Address PrevRoleRecord    = 0x320;
        constexpr Address TribeRecord       = 0x328;
        constexpr Address RarityRecord      = 0x390;
        constexpr Address NameText          = 0x498;
        constexpr Address MenaceLevel       = 0x4B8;
        constexpr Address FactionEvent      = 0x4F0;
        constexpr Address Flags             = 0x508;
    }

    constexpr std::uint32_t kHashAppNameTarGoroth     = 0xE24AEB48u; // native_hash("App_Name_TarGoroth")
    constexpr std::uint32_t kHashAppNameWitchKing     = 0x795E33C0u; // native_hash("App_Name_WitchKing")
    constexpr std::uint32_t kHashAppNameIsildur       = 0xBA99C77Eu; // native_hash("App_Name_Isildur")
    constexpr std::uint32_t kHashAppNameNazgulSisters = 0x73A403ABu; // native_hash("DLC3_NazgulSister_Name")
    constexpr std::uint32_t kHashAppNameSuladan       = 0xCC7E079Cu; // native_hash("App_Name_Suladan") [verified in Patch_01_LC]
    constexpr std::uint32_t kHashAppNameHammerhand    = 0x64677AA4u; // 'Helm Mao-de-martelo' / 'Helm Hammerhand' [verified in Patch_01_LC:string.strdb]
    constexpr std::uint32_t kHashAppNameSauron        = 0xA67AEDF8u; // native_hash("App_Name_Sauron") -> 'Sauron' [verified in Patch_02:ptbr/string.strdb]
    constexpr std::uint32_t kHashAppNameSauronWarForm = 0x757C6B46u; // native_hash("App_Name_Sauron_WarForm") -> C++ override (PT-BR/EN)
    constexpr std::uint32_t kHashAppNameAnnatar       = 0xF71CBDE8u; // 'Sauron (Fair Form)' / 'Sauron (Forma Bela)' -> C++ override 'Annatar, o Senhor dos Presentes' / 'Annatar, Lord of Gifts'
    constexpr std::uint32_t kHashAppNameBaranor       = 0x5EFE054Fu; // 'Baranor' [verified in hotchunk.arch06:database/string/{ptbr,enus}/string.strdb]
    constexpr std::uint32_t kHashAppNameIdril         = 0x5D06A9DDu; // 'Segunda Capita Idril' [verified in ptbr string.strdb]
    constexpr std::uint32_t kHashAppNameCastamir      = 0x91F31B19u; // native_hash("GP_Castimir") -> 'General Castamir' [verified real hash in ptbr string.strdb!]

    std::atomic<Address> g_gameBase{};
    std::atomic<Address> g_gameImageEnd{};
    std::atomic<Address> g_targetCaptain{};
    std::array<Address, 6> g_originalLook{};
    bool g_hasOriginalLook{};

    std::vector<CatalogItem> g_classes;
    std::vector<CatalogItem> g_models;
    std::vector<CatalogItem> g_modelPieces;
    std::vector<CatalogItem> g_modelHeads;
    std::vector<CatalogItem> g_items;
    std::vector<CatalogItem> g_weaponData;
    std::vector<CatalogItem> g_armorData;
    std::vector<CatalogItem> g_dynBundles;
    std::vector<CatalogItem> g_combatTrees;
    std::vector<CatalogItem> g_combatCharTypes;
    std::vector<CatalogItem> g_aiCharTypes;
    std::vector<CatalogItem> g_alignments;
    std::vector<CatalogItem> g_personalities;
    std::vector<CatalogItem> g_roles;
    std::vector<CatalogItem> g_tribes;
    std::vector<CatalogItem> g_rarities;
    std::vector<CatalogItem> g_traitPickers;
    std::vector<CatalogItem> g_aiTemplates;
    std::vector<CatalogItem> g_audioHookKeys;
    std::vector<CatalogItem> g_dialogEvents;
    std::string g_voiceCatMatchedName;
    std::string g_dlgCatMatchedName;
    std::string g_audioCatSample;

    struct BossRecords
    {
        bool ready{};
        bool tarGorothReady{};
        bool witchKingReady{};
        bool isildurReady{};
        bool sistersReady{};
        bool suladanReady{};
        bool helmReady{};
        bool sauronWarReady{};
        bool annatarReady{};
        bool baranorReady{};
        bool idrilReady{};
        bool castamirReady{};
        Address charBalrog{};
        Address bundleBalrog{};
        Address treeBalrog{};
        Address persSilent{};
        Address roleEmpty{};
        Address roleSisters{};
        Address tribeSauron{};
        Address rarityLegendary{};
        Address pickerLegendary{};
        Address equipWhip{};
        Address dynBundleWhip{};
        Address itemMeleeWhip{};
        Address itemRangedWhip{};
        Address itemHeadFx{};

        Address charWitchKing{};
        Address bundleWitchKing{};
        Address treeWitchKing{};
        Address persWitchKing{};
        Address tribeMystic{};
        Address equipWkMace{};
        Address dynBundleWkMace{};
        Address itemWkMace{};
        Address itemWkCurse{};
        Address itemWkCurseCantPath{};
        Address itemWkRageAoe{};
        Address itemIAmWk{};          // kept only to purge if lingering in FM+0x50 passive vector
        Address itemBrokenEvent{};    // Inventory.Item:EventItem_I_Am_Broken
        Address itemUnbreakable{};    // Inventory.Item:Unbreakable

        Address charIsildur{};
        Address bundleIsildur{};
        Address treeIsildur{};
        Address persIsildur{};
        Address equipIsSword{};
        Address dynBundleIsSword{};
        Address itemIsSword{};
        Address itemIsFinalBattle{};
        Address itemIsWarform{};
        Address itemIAmIsildur{};     // kept only to purge if lingering in FM+0x50 passive vector

        Address charTwin1{};
        Address charTwin2{};
        Address bundleSisters{};
        Address treeSisters{};
        Address persSisters{};
        Address equipSickleChain{};
        Address dynBundleSickleChain{};
        Address itemSickleChain{};
        Address itemSistersCluster{};
        Address itemWkCurseFar{};
        Address itemIAmNazgulGeneric{};
        Address pickerTwinMount{};
        Address charTypeNazgul{};
        Address charTypeBaranor{};      // Combat.CharacterType:Gondorian [0x5BF000B4] (real ent+0x2B20 type!)
        Address aiCharTypeBaranor{};    // AI.CharacterTypes:Family_Hallas [0x40200017] (model metadata)
        Address aiTplTwin2{};

        Address charSuladan{};
        Address bundleSuladan{};
        Address treeSuladan{};
        Address persSuladan{};
        Address equipSulSword{};
        Address dynBundleSulSword{};
        Address itemSulSword{};
        Address itemIAmSuladan{};     // kept only to purge if lingering in FM+0x50 passive vector

        Address charHelm{};
        Address bundleHelm{};
        Address treeHelm{};
        Address persHelm{};
        Address equipHelmHammer{};
        Address dynBundleHelmHammer{};
        Address itemHelmHammer{};
        Address itemIAmHelm{};        // kept only to purge if lingering in FM+0x50 passive vector

        Address charSauronWar{};
        Address bundleSauronWar{};
        Address treeSauronWar{};
        Address persSauronWar{};
        Address roleSauronWar{};      // v0.11.1-dev: dedicated orphan Role_Banished [0x87A000EA] -> SRN_Combat_Idle UI anim
        Address equipSauronMace{};
        Address dynBundleSauronMace{};
        Address itemSauronMace{};
        Address itemIAmSauronWar{};   // CRITICAL: DO NOT purge! Kept in InventorySetup [0x48D0004D] for spawn-time playbook loading (0xA85000D6 stripped from melee attacks in v80)

        Address charAnnatar{};        // Sauron_FairForm [0x851000EF]
        Address bundleAnnatar{};      // Server.NPCBundle:Sauron_FairForm [0x11700075]
        Address treeAnnatar{};        // Combat.Tree:AI_Sauron_FairForm [0x21F00077]
        Address persAnnatar{};
        Address roleAnnatar{};        // v85 exclusive Faction.Role [0x87A0023A] -> SRN_Combat_Idle UI anim
        Address itemAnnatarSword{};   // Sauron_1HS_ElvenSwordT3 [0x6E4003D5] (embedded in sauron_fairform.bndl)
        Address itemAnnatarHair{};    // Sauron_FairForm_Hair [0x6E400750] (embedded in sauron_fairform.bndl)
        Address equipAnnatarSword{};  // Inventory.EquippedItemData:Sauron_1HS_ElvenSwordT3 [0xA290012B] (p0/s* +0x40/+0x48)
        Address armorAnnatarHair{};   // Inventory.ArmorData:AD_Sauron_FairForm_Hair [0x62200061] (p*/s9 +0x40/+0x48)
        Address itemIAmAnnatar{};     // CRITICAL: DO NOT purge! I_Am_Nazgul_Sauron_Fair [0x6E400896]
        Address charBaranor{};        // Gondorian_Baranor [0x851000A5] (95-bone human NPC, Stage 1)
        Address bundleBaranor{};      // Server.NPCBundle:Baranor [0x1170003A]
        Address treeBaranor{};        // Cloned Combat.Tree [0x21F000DF] (_Base_AI_Gondorian_Named)
        Address persBaranor{};
        Address roleBaranor{};        // Dedicated 0-xref Faction.Role [0x87A00333] (Role_Unkillable_Merc -> _Role_EmptyString)
        Address itemBaranorSword{};   // Gondorian_1HS_CaptainSword [0x6E4011DB]
        std::array<Address, 16> baranorExtraItems{};
        std::size_t baranorExtraItemCount = 0;
        Address charIdril{};          // Gondorian_Idril [0x851000AA] (90-bone idril_base.skel)
        Address bundleIdril{};        // Server.NPCBundle:Idril [0x11700038]
        Address treeIdril{};          // Combat.Tree:AI_Gondorian_Idril [0x21F00026]
        Address persIdril{};
        Address roleIdril{};          // Dedicated 0-xref Faction.Role [0x87A0027A]
        Address itemIdrilSword{};     // Gondorian_1HS_Longsword [0xA2900328]
        Address itemIdrilHair{};      // Idril_Hair [0x6E40080D]
        Address itemIdrilInfBleed{};  // Item_InfiniteBleedOut [0x6E401417] (purged)
        std::array<Address, 16> idrilExtraItems{};
        std::size_t idrilExtraItemCount = 0;
        Address charCastamir{};       // Gondorian_Castamir [0x85100016] (95-bone castamir.embb)
        Address bundleCastamir{};     // Server.NPCBundle:Castamir [0x11700040]
        Address treeCastamir{};       // Combat.Tree:AI_Gondorian_Castamir [0x21F00106]
        Address persCastamir{};
        Address roleCastamir{};       // Dedicated 0-xref Faction.Role [0x87A002EC]
        Address itemCastamirSword{};  // Gondorian_1HS_CaptainSword [0x6E4011DB]
        Address itemCastamirInfBleed{}; // Item_InfiniteBleedOut [0x6E401417] (purged)
        std::array<Address, 16> castamirExtraItems{};
        std::size_t castamirExtraItemCount = 0;
        Address tribeGondor{};        // Optional tribe record (fallback: tribeSauron / keep native)
        Address charTypeFellBeast{};
        Address charTypeBalrog{};
        Address alignPlayer{};
        Address alignPlayerFollowerBeast{};
        Address alignBuddyFollowerBeast{};
        Address alignDuelistA{};
        Address alignDuelistB{};
        Address alignDuelistC{};
        Address alignOrcFactionA{};
        Address alignOrcFactionABeast{};
        Address alignDlc3OrcFactionA{};
        Address alignEnemyAll{};
        Address alignFellBeast{};
        Address alignDamageWildBeasts{};
        std::array<Address, 15> bossVoiceKeys{}; // 0..5 primary, 6..9 extra dx_*, 10=SauronWar, 11=Annatar, 12=Baranor, 13=Idril, 14=Castamir
        std::array<std::int8_t, 15> bossVoiceKeyOwner{}; // 0..10=bossIdx, 99=anyNazgul
        Address keyCharAttack{};
        Address keyCharAlert{};
        Address keyCbtBehav{};
        Address keyEnemyAtkStart{};

        std::vector<Address> immunityPickers;
        std::vector<Address> whitelistedBossModels;
        std::vector<Address> whitelistedBossBundles;
        std::vector<Address> whitelistedBossCharTypes;
    } g_tgRecords;

    struct WeaponDynLoaderState
    {
        const char* debugName{};
        Address equipRec{};
        Address dynBundleRec{};
        void* loader = nullptr;
        std::atomic<bool> started{ false };
        std::atomic<bool> busy{ false };
        std::atomic<ULONGLONG> lastTick{ 0 };
        std::atomic<bool> loggedReady{ false };

        explicit WeaponDynLoaderState(const char* name) : debugName(name) {}

        void Reset(Address equip, Address dynBundle)
        {
            equipRec = equip;
            dynBundleRec = dynBundle;
            loader = nullptr;
            started.store(false, std::memory_order_release);
            busy.store(false, std::memory_order_release);
            lastTick.store(0, std::memory_order_release);
            loggedReady.store(false, std::memory_order_release);
        }
    };

    WeaponDynLoaderState g_whipDyn{ "Balrog_1H_Whip" };
    WeaponDynLoaderState g_wkMaceDyn{ "Nazgul_1HB_WitchKing" };
    WeaponDynLoaderState g_isSwordDyn{ "Nazgul_1HS_Isildur" };
    WeaponDynLoaderState g_sickleChainDyn{ "Nazgul_Misc_SickleChain" };
    WeaponDynLoaderState g_sulSwordDyn{ "Nazgul_1HS_Suladan" };
    WeaponDynLoaderState g_helmHammerDyn{ "Nazgul_1HB_WarHammer" };
    WeaponDynLoaderState g_sauronMaceDyn{ "Sauron_1HB_FlangedMace" };

    struct TrackedBossEntity
    {
        Address ent{};
        Address fm{};
        Address charRec{};
    };

    struct PairedTwin
    {
        Address twin1{};
        Address twin2{};
    };

    std::mutex g_wkTrackMutex;
    std::array<Address, 16> g_recentWkFms{};
    std::array<TrackedBossEntity, 64> g_trackedBossEntities{};
    std::size_t g_trackedBossWriteIdx = 0;
    std::array<PairedTwin, 16> g_pairedTwins{};
    std::size_t g_pairedTwinWriteIdx = 0;
    std::atomic<int> g_setMountBlockLogs{ 0 };
    std::atomic<int> g_spawnMountDedupLogs{ 0 };
    std::atomic<bool> g_anyBossVoiceMuted{ false };
    std::atomic<bool> g_muteAllBossVoices{ false };
    std::atomic<int> g_mutedBossVoiceCount{ 0 };
    std::atomic<bool> g_idrilVoxResetPending{ false };
    std::atomic<bool> g_castamirVoxResetPending{ false };
    std::array<std::atomic<bool>, 11> g_bossVoiceMuted{};
    std::atomic<void*> g_audioHookSys{ nullptr }; // Option B scalable: cached from Hooked_DispatchAudioKey (0 new hooks!)
    std::array<std::atomic<Address>, 64> g_fastBossSrcEnts{};
    std::array<std::atomic<std::uint32_t>, 64> g_fastBossSrcIds{};
    std::array<std::atomic<std::int8_t>, 64> g_fastBossSrcTypes{};
    std::atomic<std::size_t> g_fastBossSrcWriteIdx{ 0 };
    std::atomic<int> g_voMuteDbgLogs{ 0 };
    std::atomic<int> g_voPassDbgLogs{ 0 };
    std::atomic<int> g_vo790DbgLogs{ 0 };
    std::atomic<int> g_voDlgBlkLogs{ 0 };
    std::atomic<int> g_voDlgObsLogs{ 0 };
    std::atomic<std::uint32_t> g_voMuteBlockedCount{ 0 };
    std::vector<Address> g_voiceKeyCache{}; // sorted AudioHook.Key pointers matching voice/dialogue prefixes
    std::vector<std::pair<Address, std::int8_t>> g_bossDlgEvents{}; // sorted (Dialog.Event*, bossIdx 0..6)
    // v0.10.5: Witch-king Showdown Pilot (Campaign only, swaps ONLY dx_Sh03_060b_010_WitchKing [0x8EB0118D]
    //          to 1 of 9 curated PT-BR lines via Shuffle Bag; ZERO enemy hijacking, respects F8 Mute normally).
    Address g_dlgWkShowdownTrigger = 0; // dx_Sh03_060b_010_WitchKing (0x8EB0118D)
    std::array<Address, 9> g_wkShowdownDlgPool{};
    std::array<int, 9> g_wkShowdownBag{};
    std::size_t g_wkShowdownBagPos = 0;
    std::size_t g_wkShowdownDlgCount = 0;
    std::atomic<int> g_wkShowdownLastIdx{ -1 };
    std::mutex g_wkShowdownBagMutex;
    std::atomic<std::uint32_t> g_wkShowdownRngState{ 0x5A3C9E17u };
    // v0.10.6: Isildur Showdown (Campaign only, swaps ONLY dx_Fi01_050_010_Isildur [0x8EB0339A]
    //          to 1 of 12 curated PT-BR lines via dedicated Shuffle Bag; respects F8 Mute normally).
    Address g_dlgIsildurShowdownTrigger = 0; // dx_Fi01_050_010_Isildur (0x8EB0339A)
    std::array<Address, 12> g_isildurShowdownDlgPool{};
    std::array<int, 12> g_isildurShowdownBag{};
    std::size_t g_isildurShowdownBagPos = 0;
    std::size_t g_isildurShowdownDlgCount = 0;
    std::atomic<int> g_isildurShowdownLastIdx{ -1 };
    std::mutex g_isildurShowdownBagMutex;
    std::atomic<std::uint32_t> g_isildurShowdownRngState{ 0x9E3779B9u };
    // v0.10.7: Suladan Showdown (Campaign only, swaps ONLY silent trigger dx_Bl015_030_320_Suladan [0x8EB01BBD]
    //          to 1 of 8 curated PT-BR lines via dedicated Shuffle Bag; respects F8 Mute normally).
    Address g_dlgSuladanShowdownTrigger = 0; // dx_Bl015_030_320_Suladan (0x8EB01BBD)
    std::array<Address, 8> g_suladanShowdownDlgPool{};
    std::array<int, 8> g_suladanShowdownBag{};
    std::size_t g_suladanShowdownBagPos = 0;
    std::size_t g_suladanShowdownDlgCount = 0;
    std::atomic<int> g_suladanShowdownLastIdx{ -1 };
    std::mutex g_suladanShowdownBagMutex;
    std::atomic<std::uint32_t> g_suladanShowdownRngState{ 0xC2B2AE35u };
    // v0.10.8: Helm Hammerhand Showdown (Campaign only, swaps ONLY silent trigger dx_Bl02_070_010_Helm [0x8EB02B27]
    //          to 1 of 15 curated PT-BR lines via dedicated Shuffle Bag; respects F8 Mute normally).
    Address g_dlgHelmShowdownTrigger = 0; // dx_Bl02_070_010_Helm (0x8EB02B27)
    std::array<Address, 15> g_helmShowdownDlgPool{};
    std::array<int, 15> g_helmShowdownBag{};
    std::size_t g_helmShowdownBagPos = 0;
    std::size_t g_helmShowdownDlgCount = 0;
    std::atomic<int> g_helmShowdownLastIdx{ -1 };
    std::mutex g_helmShowdownBagMutex;
    std::atomic<std::uint32_t> g_helmShowdownRngState{ 0x85EBCA6Bu };
    // v0.10.9: Nazgul Sisters Showdown (Campaign only, swaps ONLY silent trigger dx_D3FVO_010_010_Nazgul5_RZ [0x8EB03467]
    //          to 1 of 12 curated PT-BR lines via dedicated Shuffle Bag; respects F8 Mute normally, owner=3).
    Address g_dlgSistersShowdownTrigger = 0; // dx_D3FVO_010_010_Nazgul5_RZ (0x8EB03467)
    std::array<Address, 12> g_sistersShowdownDlgPool{};
    std::array<int, 12> g_sistersShowdownBag{};
    std::size_t g_sistersShowdownBagPos = 0;
    std::size_t g_sistersShowdownDlgCount = 0;
    std::atomic<int> g_sistersShowdownLastIdx{ -1 };
    std::mutex g_sistersShowdownBagMutex;
    std::atomic<std::uint32_t> g_sistersShowdownRngState{ 0xA24BAED7u };
    // v0.10.10: Tar-Goroth / Balrog Showdown (Campaign only, swaps ONLY trigger dx_Ca02_080b_010_TarGoroth [0x8EB00042]
    //           to 1 of 13 TarGoroth roar Dialog.Events via dedicated Shuffle Bag; respects F8 Mute normally, owner=0).
    Address g_dlgBalrogShowdownTrigger = 0; // dx_Ca02_080b_010_TarGoroth (0x8EB00042)
    std::array<Address, 13> g_balrogShowdownDlgPool{};
    std::array<int, 13> g_balrogShowdownBag{};
    std::size_t g_balrogShowdownBagPos = 0;
    std::size_t g_balrogShowdownDlgCount = 0;
    std::atomic<int> g_balrogShowdownLastIdx{ -1 };
    std::mutex g_balrogShowdownBagMutex;
    std::atomic<std::uint32_t> g_balrogShowdownRngState{ 0x7F4A7C15u };
    // v0.11.4-dev: Sauron (War Form) Showdown (Campaign only, swaps ONLY dx_Fi01_220a_030_Sauron [0x8EB002DA]
    //              to 1 of 12 curated PT-BR lines via dedicated Shuffle Bag; respects F8 Mute normally, owner=6).
    Address g_dlgSauronShowdownTrigger = 0; // dx_Fi01_220a_030_Sauron (0x8EB002DA)
    std::array<Address, 12> g_sauronShowdownDlgPool{};
    std::array<int, 12> g_sauronShowdownBag{};
    std::size_t g_sauronShowdownBagPos = 0;
    std::size_t g_sauronShowdownDlgCount = 0;
    std::atomic<int> g_sauronShowdownLastIdx{ -1 };
    std::mutex g_sauronShowdownBagMutex;
    std::atomic<std::uint32_t> g_sauronShowdownRngState{ 0x517CC1B7u };
    // v0.12.2-dev: Annatar (Fair Form) Showdown (Campaign only, swaps ONLY dx_Fi01_220a_010_Sauron [0x8EB0360D]
    //              to 1 of 12 curated PT-BR lines via dedicated Shuffle Bag; respects F8 Mute normally, owner=7).
    Address g_dlgAnnatarShowdownTrigger = 0; // dx_Fi01_220a_010_Sauron (0x8EB0360D)
    std::array<Address, 12> g_annatarShowdownDlgPool{};
    std::array<int, 12> g_annatarShowdownBag{};
    std::size_t g_annatarShowdownBagPos = 0;
    std::size_t g_annatarShowdownDlgCount = 0;
    std::atomic<int> g_annatarShowdownLastIdx{ -1 };
    std::mutex g_annatarShowdownBagMutex;
    std::atomic<std::uint32_t> g_annatarShowdownRngState{ 0x243F6A88u };
    Address g_dlgBaranorShowdownTrigger = 0; // dx_pr_sh_NPCSavior_Baranor (0x8EB01F02, BKHD+RIFF in presentations_ptbr.arch06)
    std::array<Address, 1> g_baranorShowdownDlgPool{};
    std::array<int, 1> g_baranorShowdownBag{};
    std::size_t g_baranorShowdownBagPos = 0;
    std::size_t g_baranorShowdownDlgCount = 0;
    std::atomic<int> g_baranorShowdownLastIdx{ -1 };
    std::atomic<ULONGLONG> g_lastBaranorShowdownMs{ 0 };
    std::mutex g_baranorShowdownBagMutex;
    std::atomic<std::uint32_t> g_baranorShowdownRngState{ 0x6A09E667u };
    Address g_dlgIdrilShowdownTrigger = 0; // dx_pr_sh_NPCSavior_Idril (0x8EB0000D, 8 atoms)
    std::atomic<ULONGLONG> g_lastIdrilShowdownMs{ 0 };
    Address g_dlgCastamirShowdownTrigger = 0; // 0x8EB00155 (silent clean trigger)
    std::atomic<ULONGLONG> g_lastCastamirShowdownMs{ 0 };
    std::atomic<bool> g_castamirPitIntroOneShotPending{ false };
    std::atomic<bool> g_siegeTickActive{ false };
    std::atomic<bool> g_thronePausedActive{ false };
    std::array<std::atomic<Address>, 64> g_fastBossEntMap{};
    std::array<std::atomic<std::int8_t>, 64> g_fastBossEntTypes{};
    std::atomic<std::size_t> g_fastBossEntWriteIdx{ 0 };
    std::array<std::atomic<Address>, 64> g_fastSpawnedBossEnts{};
    std::atomic<std::size_t> g_fastSpawnedBossIdx{ 0 };
    std::array<Address, 16> g_fastBossBundles{};
    std::size_t g_fastBossBundleCount = 0;
    std::array<Address, 16> g_fastBossModels{};
    std::size_t g_fastBossModelCount = 0;
    std::array<Address, 16> g_fastFriendlyAligns{};
    std::size_t g_fastFriendlyAlignCount = 0;
    std::atomic<bool> g_weaponsPreloadDone{ false };
    std::atomic<bool> g_bundlePreloadDone{ false };
    std::atomic<int> g_preloadAttempts{ 0 };
    std::atomic<bool> g_hasTrackedWk{ false };
    std::atomic<bool> g_hasLiveTrackedBoss{ false };
    std::atomic<bool> g_pendingGarrisonFix{ false };
    std::array<std::atomic<Address>, 64> g_nonBgActionCache{};

    bool IsFastSpawnedBossEnt(Address ent)
    {
        if (!ent)
            return false;
        for (const auto& slot : g_fastSpawnedBossEnts)
        {
            if (slot.load(std::memory_order_relaxed) == ent)
                return true;
        }
        return false;
    }

    bool IsLeashableNazgulRecord(Address charRec)
    {
        if (!charRec)
            return false;
        if (g_tgRecords.charWitchKing && charRec == g_tgRecords.charWitchKing)
            return true;
        if (g_tgRecords.charIsildur && charRec == g_tgRecords.charIsildur)
            return true;
        if (g_tgRecords.charTwin1 && charRec == g_tgRecords.charTwin1)
            return true;
        if (g_tgRecords.charTwin2 && charRec == g_tgRecords.charTwin2)
            return true;
        if (g_tgRecords.charSuladan && charRec == g_tgRecords.charSuladan)
            return true;
        if (g_tgRecords.charHelm && charRec == g_tgRecords.charHelm)
            return true;
        if (g_tgRecords.charSauronWar && charRec == g_tgRecords.charSauronWar)
            return true;
        if (g_tgRecords.charAnnatar && charRec == g_tgRecords.charAnnatar)
            return true;
        if (g_tgRecords.charBaranor && charRec == g_tgRecords.charBaranor)
            return true;
        if (g_tgRecords.charIdril && charRec == g_tgRecords.charIdril)
            return true;
        if (g_tgRecords.charCastamir && charRec == g_tgRecords.charCastamir)
            return true;
        return false;
    }

    bool IsAutoTeleportEligibleBoss(Address charRec)
    {
        if (!charRec)
            return false;
        if (g_tgRecords.charBalrog && charRec == g_tgRecords.charBalrog)
            return Settings::leashBalrog;
        if ((g_tgRecords.charBaranor && charRec == g_tgRecords.charBaranor) ||
            (g_tgRecords.charIdril && charRec == g_tgRecords.charIdril) ||
            (g_tgRecords.charCastamir && charRec == g_tgRecords.charCastamir))
            return Settings::leashHumans;
        return IsLeashableNazgulRecord(charRec);
    }

    std::int8_t BossIdxFromCharRec(Address charRec)
    {
        if (!charRec) return -1;
        if (g_tgRecords.charBalrog && charRec == g_tgRecords.charBalrog) return 0;
        if (g_tgRecords.charWitchKing && charRec == g_tgRecords.charWitchKing) return 1;
        if (g_tgRecords.charIsildur && charRec == g_tgRecords.charIsildur) return 2;
        if ((g_tgRecords.charTwin1 && charRec == g_tgRecords.charTwin1) ||
            (g_tgRecords.charTwin2 && charRec == g_tgRecords.charTwin2)) return 3;
        if (g_tgRecords.charSuladan && charRec == g_tgRecords.charSuladan) return 4;
        if (g_tgRecords.charHelm && charRec == g_tgRecords.charHelm) return 5;
        if (g_tgRecords.charSauronWar && charRec == g_tgRecords.charSauronWar) return 6;
        if (g_tgRecords.charAnnatar && charRec == g_tgRecords.charAnnatar) return 7;
        if (g_tgRecords.charBaranor && charRec == g_tgRecords.charBaranor) return 8;
        if (g_tgRecords.charIdril && charRec == g_tgRecords.charIdril) return 9;
        if (g_tgRecords.charCastamir && charRec == g_tgRecords.charCastamir) return 10;
        return -1;
    }

    bool FastPtrOk(const void* ptr);

    __declspec(noinline) std::uint32_t TryReadEntityAudioSrcIdSafe(Address ent)
    {
        __try
        {
            if (!FastPtrOk(reinterpret_cast<const void*>(ent)))
                return 0u;
            const Address srcObj = *reinterpret_cast<const Address*>(ent + 0x2808);
            if (!FastPtrOk(reinterpret_cast<const void*>(srcObj)))
                return 0u;
            return *reinterpret_cast<const std::uint32_t*>(srcObj + 0x8);
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            return 0u;
        }
    }

    bool IsCachedVoiceKeyRec(Address keyRec)
    {
        if (!keyRec || g_voiceKeyCache.empty())
            return false;
        return std::binary_search(g_voiceKeyCache.begin(), g_voiceKeyCache.end(), keyRec);
    }

    void ClearFastTrackingForEntity(Address ent)
    {
        if (!ent)
            return;
        for (auto& slot : g_fastSpawnedBossEnts)
        {
            if (slot.load(std::memory_order_relaxed) == ent)
                slot.store(0, std::memory_order_relaxed);
        }
        for (std::size_t i = 0; i < g_fastBossSrcIds.size(); ++i)
        {
            if (g_fastBossSrcEnts[i].load(std::memory_order_relaxed) == ent)
            {
                g_fastBossSrcIds[i].store(0u, std::memory_order_relaxed);
                g_fastBossSrcTypes[i].store(-1, std::memory_order_relaxed);
                g_fastBossSrcEnts[i].store(0, std::memory_order_relaxed);
            }
        }
        for (std::size_t i = 0; i < g_fastBossEntMap.size(); ++i)
        {
            if (g_fastBossEntMap[i].load(std::memory_order_relaxed) == ent)
            {
                g_fastBossEntMap[i].store(0, std::memory_order_relaxed);
                g_fastBossEntTypes[i].store(-1, std::memory_order_relaxed);
            }
        }
    }

    int GetFastBossIdxByEntity(Address ent)
    {
        if (!ent)
            return -1;
        for (std::size_t i = 0; i < g_fastBossEntMap.size(); ++i)
        {
            if (g_fastBossEntMap[i].load(std::memory_order_relaxed) == ent)
                return static_cast<int>(g_fastBossEntTypes[i].load(std::memory_order_relaxed));
        }
        return -1;
    }

    void RecordBossEntityType(Address ent, Address charRec)
    {
        const std::int8_t bIdx = BossIdxFromCharRec(charRec);
        if (bIdx < 0 || !ent)
            return;
        for (std::size_t i = 0; i < g_fastBossEntMap.size(); ++i)
        {
            if (g_fastBossEntMap[i].load(std::memory_order_relaxed) == ent)
            {
                g_fastBossEntTypes[i].store(bIdx, std::memory_order_relaxed);
                return;
            }
        }
        for (std::size_t i = 0; i < g_fastBossEntMap.size(); ++i)
        {
            Address expected = 0;
            if (g_fastBossEntMap[i].compare_exchange_strong(expected, ent, std::memory_order_relaxed))
            {
                g_fastBossEntTypes[i].store(bIdx, std::memory_order_relaxed);
                return;
            }
        }
        const std::size_t idx = g_fastBossEntWriteIdx.fetch_add(1, std::memory_order_relaxed) % g_fastBossEntMap.size();
        g_fastBossEntTypes[idx].store(bIdx, std::memory_order_relaxed);
        g_fastBossEntMap[idx].store(ent, std::memory_order_relaxed);
    }

    void ClearAllBossTrackingAtomic()
    {
        for (auto& slot : g_fastSpawnedBossEnts)
            slot.store(0, std::memory_order_relaxed);
        for (std::size_t i = 0; i < g_fastBossSrcIds.size(); ++i)
        {
            g_fastBossSrcIds[i].store(0u, std::memory_order_relaxed);
            g_fastBossSrcTypes[i].store(-1, std::memory_order_relaxed);
            g_fastBossSrcEnts[i].store(0, std::memory_order_relaxed);
        }
        for (std::size_t i = 0; i < g_fastBossEntMap.size(); ++i)
        {
            g_fastBossEntMap[i].store(0, std::memory_order_relaxed);
            g_fastBossEntTypes[i].store(-1, std::memory_order_relaxed);
        }
        g_fastBossEntWriteIdx.store(0, std::memory_order_relaxed);
        g_fastBossSrcWriteIdx.store(0, std::memory_order_relaxed);
        {
            std::lock_guard<std::mutex> lock(g_wkTrackMutex);
            g_recentWkFms.fill(0);
            g_trackedBossEntities.fill({});
            g_trackedBossWriteIdx = 0;
            g_pairedTwins.fill({});
            g_pairedTwinWriteIdx = 0;
        }
        g_hasLiveTrackedBoss.store(false, std::memory_order_relaxed);
        g_hasTrackedWk.store(false, std::memory_order_relaxed);
    }

    void RecordBossSrcId(Address ent, Address charRec)
    {
        const std::int8_t bIdx = BossIdxFromCharRec(charRec);
        if (bIdx < 0 || !ent)
            return;
        const std::uint32_t srcId = TryReadEntityAudioSrcIdSafe(ent);
        if (srcId == 0u)
            return;
        // Evict any stale slot claiming the same entity with a different srcId
        for (std::size_t i = 0; i < g_fastBossSrcIds.size(); ++i)
        {
            if (g_fastBossSrcIds[i].load(std::memory_order_relaxed) == srcId)
            {
                g_fastBossSrcTypes[i].store(bIdx, std::memory_order_relaxed);
                g_fastBossSrcEnts[i].store(ent, std::memory_order_relaxed);
                return;
            }
            if (g_fastBossSrcEnts[i].load(std::memory_order_relaxed) == ent)
            {
                g_fastBossSrcIds[i].store(srcId, std::memory_order_relaxed);
                g_fastBossSrcTypes[i].store(bIdx, std::memory_order_relaxed);
                return;
            }
        }
        for (std::size_t i = 0; i < g_fastBossSrcIds.size(); ++i)
        {
            std::uint32_t expected = 0u;
            if (g_fastBossSrcIds[i].compare_exchange_strong(expected, srcId, std::memory_order_relaxed))
            {
                g_fastBossSrcTypes[i].store(bIdx, std::memory_order_relaxed);
                g_fastBossSrcEnts[i].store(ent, std::memory_order_relaxed);
                return;
            }
        }
        const std::size_t idx = g_fastBossSrcWriteIdx.fetch_add(1, std::memory_order_relaxed) % g_fastBossSrcIds.size();
        g_fastBossSrcTypes[idx].store(bIdx, std::memory_order_relaxed);
        g_fastBossSrcEnts[idx].store(ent, std::memory_order_relaxed);
        g_fastBossSrcIds[idx].store(srcId, std::memory_order_relaxed);
    }

    void RegisterSpawnedBossEntity(Address ent, Address fm, Address charRec)
    {
        if (!ent)
            return;
        g_hasLiveTrackedBoss.store(true, std::memory_order_release);
        RecordBossEntityType(ent, charRec);

        // v0.9.1 UAF fix: evict any prior dead entity belonging to the same FactionMember!
        std::vector<Address> evictedEnts;
        {
            std::lock_guard<std::mutex> lock(g_wkTrackMutex);
            if (fm != 0)
            {
                for (auto& entry : g_trackedBossEntities)
                {
                    if (entry.ent != 0 && entry.fm == fm && entry.ent != ent)
                    {
                        evictedEnts.push_back(entry.ent);
                        entry = {};
                    }
                }
            }
        }
        for (Address oldEnt : evictedEnts)
            ClearFastTrackingForEntity(oldEnt);

        if (!IsFastSpawnedBossEnt(ent))
        {
            bool placed = false;
            for (auto& slot : g_fastSpawnedBossEnts)
            {
                Address expected = 0;
                if (slot.compare_exchange_strong(expected, ent, std::memory_order_relaxed))
                {
                    placed = true;
                    break;
                }
            }
            if (!placed)
            {
                const std::size_t idx = g_fastSpawnedBossIdx.fetch_add(1, std::memory_order_relaxed) % g_fastSpawnedBossEnts.size();
                g_fastSpawnedBossEnts[idx].store(ent, std::memory_order_relaxed);
            }
        }

        std::lock_guard<std::mutex> lock(g_wkTrackMutex);
        for (auto& entry : g_trackedBossEntities)
        {
            if (entry.ent == ent)
            {
                if (fm) entry.fm = fm;
                if (charRec) entry.charRec = charRec;
                return;
            }
        }
        for (auto& entry : g_trackedBossEntities)
        {
            if (entry.ent == 0)
            {
                entry = { ent, fm, charRec };
                return;
            }
        }
        g_trackedBossEntities[g_trackedBossWriteIdx % g_trackedBossEntities.size()] = { ent, fm, charRec };
        ++g_trackedBossWriteIdx;
    }

    void RecordPairedTwin(Address twin1, Address twin2)
    {
        if (!twin1 || !twin2 || twin1 == twin2)
            return;
        std::lock_guard<std::mutex> lock(g_wkTrackMutex);
        for (auto& p : g_pairedTwins)
        {
            if (p.twin2 == twin2)
            {
                p.twin1 = twin1;
                return;
            }
        }
        for (auto& p : g_pairedTwins)
        {
            if (p.twin2 == 0)
            {
                p = { twin1, twin2 };
                return;
            }
        }
        g_pairedTwins[g_pairedTwinWriteIdx % g_pairedTwins.size()] = { twin1, twin2 };
        ++g_pairedTwinWriteIdx;
    }

    void TrackActiveWkFm(Address fm)
    {
        if (!fm)
            return;
        g_hasTrackedWk.store(true, std::memory_order_release);
        std::lock_guard<std::mutex> lock(g_wkTrackMutex);
        for (Address existing : g_recentWkFms)
        {
            if (existing == fm)
                return;
        }
        static std::size_t s_evictCursor = 0;
        for (Address& slot : g_recentWkFms)
        {
            if (slot == 0)
            {
                slot = fm;
                return;
            }
        }
        g_recentWkFms[s_evictCursor % g_recentWkFms.size()] = fm;
        ++s_evictCursor;
        g_recentWkFms[0] = fm;
    }

    struct InlineHook
    {
        Address target{};
        Address block{};
        std::size_t patchLen{};
        std::uint8_t original[24]{};
        bool installed{};
    };

    using IsBundleLoadedFn = bool(__fastcall*)(void* bundleMgr, void* bundleRec);
    using SpawnGateFn = bool(__fastcall*)(void* spawnerCtx, void* archetypeRec, void* logCtx);
    using SpawnGateInnerFn = bool(__fastcall*)(void* spawnerCtx, void* remappedArchRec, void* spawner160);
    using SpawnerAssaultFn = bool(__fastcall*)(void* spawnerCtx, void* a2, void* logCtx);
    using ResolveSpawnFmFn = void*(__fastcall*)(void* factionSystem, void* factionRec, void* slotFilter);
    using SummonActionFn = bool(__fastcall*)(void* action, void* a2, void* a3);
    using QueueFmSpawnFn = void*(__fastcall*)(void* queue, void* fm, void* posRot, void* nameStr, void* opt, std::uint32_t hash, std::uint8_t superJump);
    using QueueFmSpawnExecuteFn = void*(__fastcall*)(void* req);
    using SpawnCharacterFromFmFn = void*(__fastcall*)(void* spawnOwner, void* aiTemplate, void* fmArg, void* posRot, void* arg5);
    using ShouldDamageByAlignmentFn = bool(__fastcall*)(void* victimCombatComp, void* attackerCharEntity, void* arg3, void* attackData);
    using ApplyDamageInternalFn = void(__fastcall*)(void* victimCombatComp, void* dmgInfo);
    using PlayerUpdateFn = void(__fastcall*)(void* player, void* updateCtx);
    using PlayerCombatTickFn = void(__fastcall*)(void* playerCombatComp);
    using SetMountCoreFn = bool(__fastcall*)(void* thisObj, void* seat, void* rider, void* mount);
    using SpawnMountForRiderFn = void*(__fastcall*)(void* riderEntity, void* mountAiTemplateRec);
    using DispatchAudioKeyFn = void(__fastcall*)(void* audioHookSys, void* keyRec, std::uint32_t srcId, std::uint32_t tgtId);
    using DispatchAudioKeyEntityFn = void(__fastcall*)(void* audioHookSys, void* keyRec, void* srcEntity, void* tgtEntity);
    using EvalDialogEventFn = void*(__fastcall*)(void* mgr, void* dialogEntry, void* speakerCtx, std::uint32_t lastTimeOrId, std::uint8_t flag);
    using IsDialogSuppressedFn = bool(__fastcall*)(void* mgrOrCooldown, void* dialogRecOrData, void* speakerCtx, std::uint32_t lastTimeOrId);

    InlineHook g_isBundleLoadedHook{};
    InlineHook g_spawnGateHook{};
    InlineHook g_spawnGateInnerHook{};
    InlineHook g_spawnerAssaultHook{};
    InlineHook g_summonActionHook{};
    InlineHook g_queueFmSpawnHook{};
    InlineHook g_queueFmSpawnExecHook{};
    InlineHook g_spawnCharFmHook{};
    InlineHook g_shouldDmgAlignHook{};
    InlineHook g_applyDamageHook{};
    InlineHook g_playerUpdateHook{};
    InlineHook g_playerCombatTickHook{};
    InlineHook g_setMountCoreHook{};
    InlineHook g_spawnMountHook{};
    InlineHook g_dispatchAudioKeyHook{};
    InlineHook g_dispatchAudioKeyEntHook{};
    InlineHook g_dispatchAudioKeyEvt9Hook{};
    InlineHook g_dispatchAudioKeyLuaHook{};
    InlineHook g_evalDialogEventHook{};
    InlineHook g_isDialogSuppressedHook{};
    InlineHook g_lookupLocStrHook{};
    std::atomic<std::int8_t> g_locIsPtBr{ -1 }; // -1=probe, 0=EN, 1=PT-BR
    std::atomic<int> g_summonDiagLogs{ 0 };
    IsBundleLoadedFn g_origIsBundleLoaded = nullptr;
    SpawnGateFn g_origSpawnGate = nullptr;
    SpawnGateInnerFn g_origSpawnGateInner = nullptr;
    SpawnerAssaultFn g_origSpawnerAssault = nullptr;
    SummonActionFn g_origSummonAction = nullptr;
    QueueFmSpawnFn g_origQueueFmSpawn = nullptr;
    QueueFmSpawnExecuteFn g_origQueueFmSpawnExecute = nullptr;
    SpawnCharacterFromFmFn g_origSpawnCharacterFromFM = nullptr;
    ShouldDamageByAlignmentFn g_origShouldDamageByAlignment = nullptr;
    ApplyDamageInternalFn g_origApplyDamageInternal = nullptr;
    PlayerUpdateFn g_origPlayerUpdate = nullptr;
    PlayerCombatTickFn g_origPlayerCombatTick = nullptr;
    SetMountCoreFn g_origSetMountCore = nullptr;
    SpawnMountForRiderFn g_origSpawnMountForRider = nullptr;
    DispatchAudioKeyFn g_origDispatchAudioKey = nullptr;
    DispatchAudioKeyEntityFn g_origDispatchAudioKeyEnt = nullptr;
    DispatchAudioKeyEntityFn g_origDispatchAudioKeyEvt9 = nullptr;
    DispatchAudioKeyEntityFn g_origDispatchAudioKeyLua = nullptr;
    EvalDialogEventFn g_origEvalDialogEvent = nullptr;
    IsDialogSuppressedFn g_origIsDialogSuppressed = nullptr;
    std::atomic<bool> g_runtimeHooksReady{ false };
    std::atomic<bool> g_cachedSiegeActive{ false };
    std::atomic<bool> g_siegeLatchedForMap{ false };
    std::atomic<bool> g_forceImmediateSiegeScan{ true };
    std::atomic<ULONGLONG> g_mapTransitionUntilTick{ 0 };
    std::atomic<int> g_autoTpExceptLogs{ 0 };
    std::atomic<int> g_preSpawnDiagLogs{ 0 };
    std::atomic<ULONGLONG> g_fortAssaultStartTick{ 0 };
    std::atomic<bool> g_siegeSummaryLoggedForMap{ false };
    std::atomic<int> g_slotDiagDumpsForMap{ 0 };
    std::atomic<int> g_postFortGameplayTicks{ 0 };
    std::atomic<Address> g_lastMissionPtr{ 0 };
    std::atomic<std::uint32_t> g_puCallCount{ 0 };
    std::atomic<std::uint32_t> g_saCallCount{ 0 };
    std::atomic<std::uint32_t> g_ptCallCount{ 0 };
    std::atomic<bool> g_openWorldPoLoggedForMap{ false };
    std::atomic<bool> g_poGroupMissLogged{ false };
    std::atomic<int> g_fallbackSpawnedThisMap{ 0 };
    struct PoCachedLeader
    {
        Address fm{};
        Address charRec{};
        std::uint32_t nameHash{};
        std::uint32_t id174{};
        std::uint32_t levelRaw{};
        std::size_t poolIdx{};
        bool valid{};
    };
    std::mutex g_poCacheMutex;
    std::array<PoCachedLeader, 6> g_poCachedLeaders{};
    Address g_poCachedFac = 0;
    std::atomic<int> g_poCachedCount{ 0 };
    std::atomic<ULONGLONG> g_lastFallbackSpawnTick{ 0 };
    std::mutex g_fallbackMutex;
    std::array<Address, 16> g_fallbackAttemptedFms{};
    std::size_t g_fallbackAttemptIdx = 0;
    std::mutex g_cleanBossFmMutex;
    std::array<Address, 128> g_cleanRepairedBossFms{};
    std::size_t g_cleanRepairedBossIdx = 0;
    thread_local bool t_inBundleRequest = false;
    thread_local bool t_inAutoRepair = false;
    thread_local int t_queueFmSpawnCount = 0;

    CaptainTemplate g_savedTemplate;
    std::string g_status = "Waiting for game data to load.";
    std::string g_lastAction = "No conversion executed yet.";
    std::atomic<bool> g_running{ true };
    std::atomic<bool> g_hookInstalled{};
    Address g_hookAddress{};
    Address g_hookBlock{};
    std::uint8_t g_originalBytes[6]{};
    int g_selectedBossPreset = 0;
    int g_selectedClass = -1;
    char g_filter[96] = "Balrog";
    int g_selectedLookSlot = 0;
    int g_selectedLookEntry = -1;
    char g_lookFilter[96] = "Balrog";

    bool IsReadable(Address address, std::size_t size)
    {
        if (!address || size == 0)
            return false;

        MEMORY_BASIC_INFORMATION info{};
        if (!VirtualQuery(reinterpret_cast<void*>(address), &info, sizeof(info)))
            return false;

        const DWORD noAccess = PAGE_NOACCESS | PAGE_GUARD;
        const DWORD protection = info.Protect & 0xff;
        const bool readable = protection == PAGE_READONLY || protection == PAGE_READWRITE ||
            protection == PAGE_WRITECOPY || protection == PAGE_EXECUTE_READ ||
            protection == PAGE_EXECUTE_READWRITE || protection == PAGE_EXECUTE_WRITECOPY;
        const Address end = address + size;
        const Address regionEnd = reinterpret_cast<Address>(info.BaseAddress) + info.RegionSize;
        return info.State == MEM_COMMIT && !(info.Protect & noAccess) && readable && end >= address && end <= regionEnd;
    }

    template <typename T>
    bool Read(Address address, T& value)
    {
        if (!IsReadable(address, sizeof(T)))
            return false;
        value = *reinterpret_cast<const T*>(address);
        return true;
    }

    template <typename T>
    bool WriteProtected(Address address, const T& value)
    {
        if (!IsReadable(address, sizeof(T)))
            return false;
        DWORD oldProtection = 0;
        void* dst = reinterpret_cast<void*>(address);
        if (!VirtualProtect(dst, sizeof(T), PAGE_EXECUTE_READWRITE, &oldProtection))
            return false;
        *reinterpret_cast<T*>(dst) = value;
        DWORD ignored = 0;
        VirtualProtect(dst, sizeof(T), oldProtection, &ignored);
        return true;
    }

    bool FastPtrOk(const void* ptr)
    {
        const Address a = reinterpret_cast<Address>(ptr);
        return a >= 0x10000 && a < 0x00007FFFFFFFFFFFULL;
    }

    __declspec(noinline) bool TryReadPtrSafe(Address addr, Address& outVal)
    {
        outVal = 0;
        if (!FastPtrOk(reinterpret_cast<const void*>(addr)))
            return false;
        __try
        {
            outVal = *reinterpret_cast<const Address*>(addr);
            return true;
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            outVal = 0;
            return false;
        }
    }

    template <typename T>
    __declspec(noinline) bool TryReadDirectSafe(Address addr, T& outVal)
    {
        if (!FastPtrOk(reinterpret_cast<const void*>(addr)))
            return false;
        __try
        {
            outVal = *reinterpret_cast<const T*>(addr);
            return true;
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            return false;
        }
    }

    bool IsFortAssaultEnabledFlag(Address base)
    {
        if (!base)
            return false;
        Address fortMgr = 0;
        if (!TryReadPtrSafe(base + Rva::GlobalFortAssaultMgr, fortMgr) || !FastPtrOk(reinterpret_cast<const void*>(fortMgr)))
            return false;
        std::uint8_t enabled = 0;
        return TryReadDirectSafe(fortMgr + 0x48, enabled) && enabled != 0;
    }

    bool ReadCString(Address address, std::string& value)
    {
        value.clear();
        if (!IsReadable(address, 1))
            return false;
        for (std::size_t i = 0; i < 256; ++i)
        {
            const Address cur = address + i;
            if (i > 0 && (cur & 0xFFF) == 0 && !IsReadable(cur, 1))
                return false;
            const char ch = *reinterpret_cast<const char*>(cur);
            if (!ch)
                return !value.empty();
            value.push_back(ch);
        }
        return false;
    }

    bool ContainsInsensitive(const std::string& haystack, const char* needle)
    {
        if (!needle || !*needle)
            return true;
        std::string a = haystack;
        std::string b = needle;
        std::transform(a.begin(), a.end(), a.begin(), [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
        std::transform(b.begin(), b.end(), b.begin(), [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
        return a.find(b) != std::string::npos;
    }

    Address FindRecordExact(const std::vector<CatalogItem>& catalog, const char* name)
    {
        for (const auto& item : catalog)
            if (item.name == name)
                return item.value;
        return 0;
    }

    std::string ReadRecordName(Address recordPtr)
    {
        if (!recordPtr)
            return "";
        Address namePtr = 0;
        std::string out;
        if (Read(recordPtr + 0x20, namePtr) && ReadCString(namePtr, out))
            return out;
        return "";
    }

    template <typename Fn>
    Fn ResolveFn(Address rva)
    {
        const Address base = g_gameBase.load();
        return base ? reinterpret_cast<Fn>(base + rva) : nullptr;
    }

    Address FindPattern(HMODULE module, const Pattern& pattern, int& matches)
    {
        matches = 0;
        if (!module || pattern.bytes.empty() || pattern.bytes.size() != pattern.mask.size())
            return 0;

        auto* dos = reinterpret_cast<IMAGE_DOS_HEADER*>(module);
        if (dos->e_magic != IMAGE_DOS_SIGNATURE)
            return 0;
        auto* nt = reinterpret_cast<IMAGE_NT_HEADERS64*>(reinterpret_cast<std::uint8_t*>(module) + dos->e_lfanew);
        if (nt->Signature != IMAGE_NT_SIGNATURE)
            return 0;

        const Address start = reinterpret_cast<Address>(module);
        const Address end = start + nt->OptionalHeader.SizeOfImage;
        const std::size_t length = pattern.bytes.size();
        Address result = 0;
        for (Address cursor = start; cursor < end;)
        {
            MEMORY_BASIC_INFORMATION region{};
            if (!VirtualQuery(reinterpret_cast<void*>(cursor), &region, sizeof(region)))
                break;
            const Address regionStart = std::max(cursor, reinterpret_cast<Address>(region.BaseAddress));
            const Address regionEnd = std::min(end, reinterpret_cast<Address>(region.BaseAddress) + region.RegionSize);
            const DWORD protection = region.Protect & 0xff;
            const bool readable = protection == PAGE_READONLY || protection == PAGE_READWRITE ||
                protection == PAGE_WRITECOPY || protection == PAGE_EXECUTE_READ ||
                protection == PAGE_EXECUTE_READWRITE || protection == PAGE_EXECUTE_WRITECOPY;

            if (region.State == MEM_COMMIT && readable && !(region.Protect & (PAGE_NOACCESS | PAGE_GUARD)) && regionEnd - regionStart >= length)
            {
                for (Address candidate = regionStart; candidate + length <= regionEnd; ++candidate)
                {
                    bool equal = true;
                    for (std::size_t j = 0; j < length; ++j)
                    {
                        if (pattern.mask[j] != '?' && *reinterpret_cast<const std::uint8_t*>(candidate + j) != pattern.bytes[j])
                        {
                            equal = false;
                            break;
                        }
                    }
                    if (equal)
                    {
                        result = candidate;
                        ++matches;
                        if (matches > 1)
                            return 0;
                    }
                }
            }
            if (regionEnd <= cursor)
                break;
            cursor = regionEnd;
        }
        return matches == 1 ? result : 0;
    }

    Address AllocateNear(Address target, std::size_t size)
    {
        SYSTEM_INFO info{};
        GetSystemInfo(&info);
        const Address granularity = info.dwAllocationGranularity;
        const Address base = target & ~(granularity - 1);
        constexpr Address limit = 0x70000000;

        for (Address delta = 0; delta < limit; delta += granularity)
        {
            for (int direction : { 1, -1 })
            {
                if (delta == 0 && direction < 0)
                    continue;
                const Address candidate = direction > 0 ? base + delta : base - delta;
                if (candidate < reinterpret_cast<Address>(info.lpMinimumApplicationAddress) ||
                    candidate + size > reinterpret_cast<Address>(info.lpMaximumApplicationAddress))
                    continue;
                void* memory = VirtualAlloc(reinterpret_cast<void*>(candidate), size,
                    MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
                if (memory)
                    return reinterpret_cast<Address>(memory);
            }
        }
        return 0;
    }

    bool InstallCaptainPointerHook(HMODULE game)
    {
        const Pattern signature{ { 0x8B, 0x8B, 0xB8, 0x04, 0x00, 0x00, 0x4C, 0x8D, 0x84 }, "xxxxxxxxx" };
        int matches = 0;
        const Address site = FindPattern(game, signature, matches);
        if (!site)
        {
            g_status = matches > 1 ? "O padrao do capitao apareceu mais de uma vez; hook cancelado por seguranca." :
                "Nao encontrei o padrao de selecao de capitao desta tabela.";
            return false;
        }

        constexpr std::size_t blockSize = 0x1000;
        const Address block = AllocateNear(site, blockSize);
        if (!block)
        {
            g_status = "Nao consegui reservar memoria proxima ao codigo do jogo para o hook.";
            return false;
        }

        const Address pointerSlot = block + 0x100;
        std::uint8_t* code = reinterpret_cast<std::uint8_t*>(block);
        // mov [rip+disp32], rbx
        code[0] = 0x48; code[1] = 0x89; code[2] = 0x1D;
        const std::int32_t slotDisplacement = static_cast<std::int32_t>(pointerSlot - (block + 7));
        std::memcpy(code + 3, &slotDisplacement, sizeof(slotDisplacement));
        const std::uint8_t original[6] = { 0x8B, 0x8B, 0xB8, 0x04, 0x00, 0x00 };
        std::memcpy(code + 7, original, sizeof(original));
        code[13] = 0xFF; code[14] = 0x25;
        std::memset(code + 15, 0, 4);
        const Address returnAddress = site + 6;
        std::memcpy(code + 19, &returnAddress, sizeof(returnAddress));

        std::memcpy(g_originalBytes, reinterpret_cast<void*>(site), sizeof(g_originalBytes));
        std::uint8_t patch[6]{};
        patch[0] = 0xE9;
        const std::int32_t jumpDisplacement = static_cast<std::int32_t>(block - (site + 5));
        std::memcpy(patch + 1, &jumpDisplacement, sizeof(jumpDisplacement));
        patch[5] = 0x90;

        DWORD oldProtection = 0;
        if (!VirtualProtect(reinterpret_cast<void*>(site), sizeof(patch), PAGE_EXECUTE_READWRITE, &oldProtection))
        {
            VirtualFree(reinterpret_cast<void*>(block), 0, MEM_RELEASE);
            g_status = "O jogo nao permitiu instalar o hook do capitao.";
            return false;
        }
        std::memcpy(reinterpret_cast<void*>(site), patch, sizeof(patch));
        FlushInstructionCache(GetCurrentProcess(), reinterpret_cast<void*>(site), sizeof(patch));
        DWORD ignored = 0;
        VirtualProtect(reinterpret_cast<void*>(site), sizeof(patch), oldProtection, &ignored);

        g_hookAddress = site;
        g_hookBlock = block;
        g_hookInstalled = true;
        g_status = "Hook instalado. Abra os detalhes de um capitao no exercito.";
        return true;
    }

    bool RestoreCaptainPointerHook()
    {
        if (!g_hookInstalled.load())
            return true;
        DWORD oldProtection = 0;
        if (!VirtualProtect(reinterpret_cast<void*>(g_hookAddress), sizeof(g_originalBytes), PAGE_EXECUTE_READWRITE, &oldProtection))
            return false;
        std::memcpy(reinterpret_cast<void*>(g_hookAddress), g_originalBytes, sizeof(g_originalBytes));
        FlushInstructionCache(GetCurrentProcess(), reinterpret_cast<void*>(g_hookAddress), sizeof(g_originalBytes));
        DWORD ignored = 0;
        VirtualProtect(reinterpret_cast<void*>(g_hookAddress), sizeof(g_originalBytes), oldProtection, &ignored);
        VirtualFree(reinterpret_cast<void*>(g_hookBlock), 0, MEM_RELEASE);
        g_hookBlock = 0;
        g_hookInstalled = false;
        return true;
    }

    bool InstallInlineHook(
        Address targetRva,
        void* detourFn,
        std::size_t stolenLen,
        const std::uint8_t* expectedPrefix,
        std::size_t expectedLen,
        InlineHook& hook,
        Address& outTrampoline)
    {
        if (hook.installed || stolenLen < 5 || stolenLen > sizeof(hook.original))
            return hook.installed;

        const Address base = g_gameBase.load();
        if (!base)
            return false;

        const Address target = base + targetRva;
        if (!IsReadable(target, stolenLen))
            return false;

        if (expectedPrefix && expectedLen > 0 &&
            std::memcmp(reinterpret_cast<const void*>(target), expectedPrefix, expectedLen) != 0)
        {
            ModLoader::LogAPI::GetSingleton()->Log("Captain Forms: prefixo inesperado em RVA 0x%llx; hook abortado.",
                static_cast<unsigned long long>(targetRva));
            return false;
        }

        const Address block = AllocateNear(target, 0x1000);
        if (!block)
            return false;

        std::memcpy(hook.original, reinterpret_cast<const void*>(target), stolenLen);

        // Trampoline at block + 0: stolen bytes + absolute JMP back to (target + stolenLen)
        std::uint8_t* tramp = reinterpret_cast<std::uint8_t*>(block);
        std::memcpy(tramp, hook.original, stolenLen);
        tramp[stolenLen] = 0xFF;
        tramp[stolenLen + 1] = 0x25;
        std::memset(tramp + stolenLen + 2, 0, 4);
        const Address resumeAddr = target + stolenLen;
        std::memcpy(tramp + stolenLen + 6, &resumeAddr, sizeof(resumeAddr));

        // Relay at block + 0x100: absolute JMP to detourFn
        std::uint8_t* relay = reinterpret_cast<std::uint8_t*>(block + 0x100);
        relay[0] = 0xFF;
        relay[1] = 0x25;
        std::memset(relay + 2, 0, 4);
        const Address detourAddr = reinterpret_cast<Address>(detourFn);
        std::memcpy(relay + 6, &detourAddr, sizeof(detourAddr));

        std::uint8_t patch[24]{};
        std::memset(patch, 0x90, stolenLen);
        patch[0] = 0xE9;
        const std::int32_t rel = static_cast<std::int32_t>(reinterpret_cast<Address>(relay) - (target + 5));
        std::memcpy(patch + 1, &rel, sizeof(rel));

        DWORD oldProt = 0;
        if (!VirtualProtect(reinterpret_cast<void*>(target), stolenLen, PAGE_EXECUTE_READWRITE, &oldProt))
        {
            VirtualFree(reinterpret_cast<void*>(block), 0, MEM_RELEASE);
            return false;
        }
        std::memcpy(reinterpret_cast<void*>(target), patch, stolenLen);
        FlushInstructionCache(GetCurrentProcess(), reinterpret_cast<void*>(target), stolenLen);
        DWORD ignored = 0;
        VirtualProtect(reinterpret_cast<void*>(target), stolenLen, oldProt, &ignored);

        hook.target = target;
        hook.block = block;
        hook.patchLen = stolenLen;
        hook.installed = true;
        outTrampoline = block;
        return true;
    }

    bool InstallInlineHookChainSafe(
        Address targetRva,
        void* detourFn,
        std::size_t directStolenLen,
        const std::uint8_t* expectedPrefix,
        std::size_t expectedLen,
        InlineHook& hook,
        Address& outTrampoline,
        bool& outChained)
    {
        outChained = false;
        if (hook.installed)
            return true;
        const Address base = g_gameBase.load();
        if (!base)
            return false;
        const Address target = base + targetRva;
        if (!IsReadable(target, 5))
            return false;

        const std::uint8_t* bytes = reinterpret_cast<const std::uint8_t*>(target);
        if (bytes[0] == 0xE9)
        {
            std::int32_t origRel = 0;
            std::memcpy(&origRel, bytes + 1, sizeof(origRel));
            const Address origDest = target + 5 + static_cast<std::int64_t>(origRel);
            const Address block = AllocateNear(target, 0x1000);
            if (!block)
                return false;

            std::memcpy(hook.original, bytes, 5);
            std::uint8_t* relay = reinterpret_cast<std::uint8_t*>(block + 0x100);
            relay[0] = 0xFF;
            relay[1] = 0x25;
            std::memset(relay + 2, 0, 4);
            const Address detourAddr = reinterpret_cast<Address>(detourFn);
            std::memcpy(relay + 6, &detourAddr, sizeof(detourAddr));

            std::uint8_t patch[5]{};
            patch[0] = 0xE9;
            const std::int32_t newRel = static_cast<std::int32_t>(reinterpret_cast<Address>(relay) - (target + 5));
            std::memcpy(patch + 1, &newRel, sizeof(newRel));

            DWORD oldProt = 0;
            if (!VirtualProtect(reinterpret_cast<void*>(target), 5, PAGE_EXECUTE_READWRITE, &oldProt))
            {
                VirtualFree(reinterpret_cast<void*>(block), 0, MEM_RELEASE);
                return false;
            }
            std::memcpy(reinterpret_cast<void*>(target), patch, 5);
            FlushInstructionCache(GetCurrentProcess(), reinterpret_cast<void*>(target), 5);
            DWORD ignored = 0;
            VirtualProtect(reinterpret_cast<void*>(target), 5, oldProt, &ignored);

            hook.target = target;
            hook.block = block;
            hook.patchLen = 5;
            hook.installed = true;
            outTrampoline = origDest;
            outChained = true;
            return true;
        }

        return InstallInlineHook(targetRva, detourFn, directStolenLen, expectedPrefix, expectedLen, hook, outTrampoline);
    }

    void RestoreInlineHook(InlineHook& hook)
    {
        if (!hook.installed)
            return;
        DWORD oldProt = 0;
        if (VirtualProtect(reinterpret_cast<void*>(hook.target), hook.patchLen, PAGE_EXECUTE_READWRITE, &oldProt))
        {
            std::memcpy(reinterpret_cast<void*>(hook.target), hook.original, hook.patchLen);
            FlushInstructionCache(GetCurrentProcess(), reinterpret_cast<void*>(hook.target), hook.patchLen);
            DWORD ignored = 0;
            VirtualProtect(reinterpret_cast<void*>(hook.target), hook.patchLen, oldProt, &ignored);
        }
        VirtualFree(reinterpret_cast<void*>(hook.block), 0, MEM_RELEASE);
        hook = {};
    }

    void* GetLiveBundleMgr()
    {
        const Address base = g_gameBase.load(std::memory_order_relaxed);
        if (!base)
            return nullptr;
        const Address shell = *reinterpret_cast<const Address*>(base + Rva::GlobalGameClientShell);
        if (shell < 0x10000 || shell >= 0x00007FFFFFFFFFFFULL)
            return nullptr;
        return reinterpret_cast<void*>(shell + 0x868);
    }

    bool ContainsPtrRaw(const std::vector<Address>& vec, Address ptr)
    {
        for (Address v : vec)
            if (v == ptr)
                return true;
        return false;
    }

    bool ContainsPtr(const std::vector<Address>& vec, Address ptr)
    {
        if (!ptr || !g_runtimeHooksReady.load(std::memory_order_acquire))
            return false;
        return ContainsPtrRaw(vec, ptr);
    }

    bool IsBossBundleFast(Address ptr)
    {
        if (!ptr)
            return false;
        const std::size_t n = g_fastBossBundleCount;
        for (std::size_t i = 0; i < n; ++i)
        {
            if (g_fastBossBundles[i] == ptr)
                return true;
        }
        return false;
    }

    bool IsBossModelFast(Address ptr)
    {
        if (!ptr)
            return false;
        const std::size_t n = g_fastBossModelCount;
        for (std::size_t i = 0; i < n; ++i)
        {
            if (g_fastBossModels[i] == ptr)
                return true;
        }
        return false;
    }

    bool IsFriendlyAlignmentFast(Address ptr)
    {
        if (!ptr)
            return false;
        const std::size_t n = g_fastFriendlyAlignCount;
        for (std::size_t i = 0; i < n; ++i)
        {
            if (g_fastFriendlyAligns[i] == ptr)
                return true;
        }
        return false;
    }

    void RequestBundleIfNeeded(void* bundleMgr, Address bundlePtr, ULONGLONG cooldownMs, const char* sourceTag)
    {
        if (!bundleMgr || !bundlePtr || !g_origIsBundleLoaded || t_inBundleRequest)
            return;

        static std::atomic<ULONGLONG> s_lastProactiveBalrogTick{};
        static std::atomic<ULONGLONG> s_lastProactiveWkTick{};
        static std::atomic<ULONGLONG> s_lastProactiveIsildurTick{};
        static std::atomic<ULONGLONG> s_lastProactiveSuladanTick{};
        static std::atomic<ULONGLONG> s_lastProactiveHelmTick{};
        static std::atomic<ULONGLONG> s_lastTargetedTick{};
        auto& tickSlot = (cooldownMs >= 1500)
            ? ((g_tgRecords.bundleWitchKing && bundlePtr == g_tgRecords.bundleWitchKing)
                ? s_lastProactiveWkTick
                : ((g_tgRecords.bundleIsildur && bundlePtr == g_tgRecords.bundleIsildur)
                    ? s_lastProactiveIsildurTick
                    : ((g_tgRecords.bundleSuladan && bundlePtr == g_tgRecords.bundleSuladan)
                        ? s_lastProactiveSuladanTick
                        : ((g_tgRecords.bundleHelm && bundlePtr == g_tgRecords.bundleHelm)
                            ? s_lastProactiveHelmTick
                            : s_lastProactiveBalrogTick))))
            : s_lastTargetedTick;
        const ULONGLONG now = GetTickCount64();
        ULONGLONG prev = tickSlot.load(std::memory_order_relaxed);
        if (now - prev < cooldownMs)
            return;
        if (!tickSlot.compare_exchange_strong(prev, now))
            return;

        if (g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(bundlePtr)))
            return;

        auto fnReq = ResolveFn<void(__fastcall*)(void*, void*)>(Rva::RequestBundleLoad);
        if (!fnReq)
            return;

        t_inBundleRequest = true;
        fnReq(bundleMgr, reinterpret_cast<void*>(bundlePtr));
        t_inBundleRequest = false;

        static std::atomic<int> s_reqLogCount{};
        if (s_reqLogCount.fetch_add(1) < 12)
        {
            CF_LOG_VERBOSE(
                "Captain Forms: RequestBundleLoad(%s) -> %s (0x%llx)",
                sourceTag,
                ReadRecordName(bundlePtr).c_str(),
                static_cast<unsigned long long>(bundlePtr));
        }
    }

    void* GetLiveDynResMgr()
    {
        const Address base = g_gameBase.load(std::memory_order_relaxed);
        if (!base)
            return nullptr;
        const Address gm = *reinterpret_cast<const Address*>(base + Rva::GlobalGameManagerPtr);
        if (!FastPtrOk(reinterpret_cast<const void*>(gm)))
            return nullptr;
        const Address dynMgr = *reinterpret_cast<const Address*>(gm + 0x6C88);
        if (!FastPtrOk(reinterpret_cast<const void*>(dynMgr)))
            return nullptr;
        return reinterpret_cast<void*>(dynMgr);
    }

    bool IsWeaponDynamicLoaded(const WeaponDynLoaderState& st)
    {
        if (!g_runtimeHooksReady.load(std::memory_order_acquire) || !st.dynBundleRec)
            return false;
        void* dynMgr = GetLiveDynResMgr();
        if (!dynMgr)
            return false;
        auto fnLookup = ResolveFn<void*(__fastcall*)(void*, const void*)>(Rva::LookupDynResInstance);
        auto fnResident = ResolveFn<bool(__fastcall*)(const void*)>(Rva::IsDynBundleResident);
        if (!fnLookup || !fnResident)
            return false;
        void* inst = fnLookup(dynMgr, reinterpret_cast<const void*>(st.dynBundleRec));
        if (!FastPtrOk(inst))
            return false;
        const Address bufPtr = *reinterpret_cast<const Address*>(reinterpret_cast<Address>(inst) + 0x40);
        if (!FastPtrOk(reinterpret_cast<const void*>(bufPtr)))
            return false;
        return fnResident(inst);
    }

    bool IsWhipDynamicLoaded()
    {
        return IsWeaponDynamicLoaded(g_whipDyn);
    }

    bool IsWkMaceDynamicLoaded()
    {
        return IsWeaponDynamicLoaded(g_wkMaceDyn);
    }

    bool IsIsSwordDynamicLoaded()
    {
        return IsWeaponDynamicLoaded(g_isSwordDyn);
    }

    bool IsSickleChainDynamicLoaded()
    {
        return IsWeaponDynamicLoaded(g_sickleChainDyn);
    }

    bool IsSulSwordDynamicLoaded()
    {
        return IsWeaponDynamicLoaded(g_sulSwordDyn);
    }

    bool IsHelmHammerDynamicLoaded()
    {
        return IsWeaponDynamicLoaded(g_helmHammerDyn);
    }

    bool IsSauronMaceDynamicLoaded()
    {
        return IsWeaponDynamicLoaded(g_sauronMaceDyn);
    }

    void EnsureSingleWeaponDynamicBundle(WeaponDynLoaderState& st, const char* sourceTag, ULONGLONG cooldownMs)
    {
        if (!g_runtimeHooksReady.load(std::memory_order_acquire))
            return;

        if (st.started.load(std::memory_order_acquire))
            return;

        static std::atomic<int> s_failLogs{};
        if (!st.dynBundleRec || !st.equipRec)
        {
            if (s_failLogs.fetch_add(1) < 6)
            {
                ModLoader::LogAPI::GetSingleton()->Log(
                    "Captain Forms: EnsureWeapon(%s, %s) abortado - dynBundle=0x%llx equip=0x%llx.",
                    st.debugName ? st.debugName : "?",
                    sourceTag,
                    static_cast<unsigned long long>(st.dynBundleRec),
                    static_cast<unsigned long long>(st.equipRec));
            }
            return;
        }

        if (cooldownMs > 0)
        {
            const ULONGLONG now = GetTickCount64();
            ULONGLONG prev = st.lastTick.load(std::memory_order_relaxed);
            if (now - prev < cooldownMs)
                return;
            if (!st.lastTick.compare_exchange_strong(prev, now))
                return;
        }

        if (IsWeaponDynamicLoaded(st))
        {
            st.started.store(true, std::memory_order_release);
            if (!st.loggedReady.exchange(true))
            {
                CF_LOG_VERBOSE(
                    "Captain Forms: DynamicResource %s residente em RAM (%s)!",
                    st.debugName ? st.debugName : "?",
                    sourceTag);
            }
            return;
        }

        if (st.busy.exchange(true))
            return;

        void* dynMgr = GetLiveDynResMgr();
        if (!dynMgr)
        {
            if (s_failLogs.fetch_add(1) < 6)
                CF_LOG_VERBOSE("Captain Forms: EnsureWeapon(%s, %s) aguardando GM+0x6C88 (dynMgr=null).",
                    st.debugName ? st.debugName : "?", sourceTag);
            st.busy.store(false, std::memory_order_release);
            return;
        }

        auto fnHeapAlloc = ResolveFn<void*(__fastcall*)(std::size_t)>(Rva::GameHeapAlloc);
        auto fnLoaderCtor = ResolveFn<void*(__fastcall*)(
            void*, const std::uint8_t*, const void*, const void*, std::uint32_t, void*, const void*, const void*)>(Rva::EquipBundleLoaderCtor);

        if (fnHeapAlloc && fnLoaderCtor && !st.loader)
        {
            void* mem70 = fnHeapAlloc(0x70);
            if (mem70)
            {
                std::memset(mem70, 0, 0x70);
                static const std::uint8_t kZeroFlags[5]{ 0, 0, 0, 0, 0 };
                // EquippedItemBundleLoader::ctor calls 0x400C70(GM+0x6C88, loader) -> 0x614350 internally;
                // onLoadedCbPair=nullptr is verified safe at 0x400B42 & 0x400F7A, keeping loader pinned in heap.
                st.loader = fnLoaderCtor(
                    mem70,
                    kZeroFlags,
                    nullptr,
                    reinterpret_cast<const void*>(st.equipRec),
                    0,
                    nullptr,
                    nullptr,
                    nullptr);
                st.started.store(true, std::memory_order_release);
                CF_LOG_VERBOSE(
                    "Captain Forms: DynamicResource %s iniciado via EquippedItemBundleLoader (%s) equip=0x%llx loader=0x%llx loaded=%d",
                    st.debugName ? st.debugName : "?",
                    sourceTag,
                    static_cast<unsigned long long>(st.equipRec),
                    static_cast<unsigned long long>(reinterpret_cast<Address>(st.loader)),
                    IsWeaponDynamicLoaded(st) ? 1 : 0);
            }
            else if (s_failLogs.fetch_add(1) < 6)
            {
                ModLoader::LogAPI::GetSingleton()->Log("Captain Forms: EnsureWeapon(%s, %s) GameHeapAlloc(0x70) falhou.",
                    st.debugName ? st.debugName : "?", sourceTag);
            }
        }
        else if (st.loader)
        {
            st.started.store(true, std::memory_order_release);
        }
        st.busy.store(false, std::memory_order_release);
    }

    void EnsureAllBossWeaponDynamicBundles(const char* sourceTag, ULONGLONG cooldownMs)
    {
        EnsureSingleWeaponDynamicBundle(g_whipDyn, sourceTag, cooldownMs);
        EnsureSingleWeaponDynamicBundle(g_wkMaceDyn, sourceTag, cooldownMs);
        EnsureSingleWeaponDynamicBundle(g_isSwordDyn, sourceTag, cooldownMs);
        EnsureSingleWeaponDynamicBundle(g_sickleChainDyn, sourceTag, cooldownMs);
        EnsureSingleWeaponDynamicBundle(g_sulSwordDyn, sourceTag, cooldownMs);
        EnsureSingleWeaponDynamicBundle(g_helmHammerDyn, sourceTag, cooldownMs);
        EnsureSingleWeaponDynamicBundle(g_sauronMaceDyn, sourceTag, cooldownMs);
        if (g_whipDyn.started.load(std::memory_order_acquire) &&
            g_wkMaceDyn.started.load(std::memory_order_acquire) &&
            g_isSwordDyn.started.load(std::memory_order_acquire) &&
            g_sickleChainDyn.started.load(std::memory_order_acquire) &&
            g_sulSwordDyn.started.load(std::memory_order_acquire) &&
            g_helmHammerDyn.started.load(std::memory_order_acquire) &&
            g_sauronMaceDyn.started.load(std::memory_order_acquire))
        {
            g_weaponsPreloadDone.store(true, std::memory_order_release);
        }
    }

    std::string SummarizeFMInventory(Address fm, bool& hasMeleeWhip, bool& hasWkMace, bool& hasAnySlot, int* outSlotCount = nullptr, bool* outHasIsSword = nullptr, bool* outHasSickle = nullptr, bool* outHasSulSword = nullptr, bool* outHasHelmHammer = nullptr, bool* outHasSauronMace = nullptr)
    {
        hasMeleeWhip = false;
        hasWkMace = false;
        hasAnySlot = false;
        if (outHasIsSword)
            *outHasIsSword = false;
        if (outHasSickle)
            *outHasSickle = false;
        if (outHasSulSword)
            *outHasSulSword = false;
        if (outHasHelmHammer)
            *outHasHelmHammer = false;
        if (outHasSauronMace)
            *outHasSauronMace = false;
        int count = 0;
        if (outSlotCount)
            *outSlotCount = 0;
        if (!fm || !IsReadable(fm, 0x528))
            return "unreadable";

        const Address inv = fm + FmOffset::Inventory;
        std::string summary;

        for (std::size_t i = 0; i < 10; ++i)
        {
            Address itemInst = 0;
            if (!Read(inv + i * sizeof(Address), itemInst) || !itemInst || !IsReadable(itemInst, 0x110))
                continue;
            ++count;
            std::uint8_t layer = 0;
            Address eqData40 = 0;
            Address eqData48 = 0;
            Read(itemInst + 0x100, layer);
            Read(itemInst + 0x40, eqData40);
            Read(itemInst + 0x48, eqData48);
            const bool isWhip = (g_tgRecords.equipWhip && (eqData40 == g_tgRecords.equipWhip || eqData48 == g_tgRecords.equipWhip));
            const bool isMace = (g_tgRecords.equipWkMace && (eqData40 == g_tgRecords.equipWkMace || eqData48 == g_tgRecords.equipWkMace));
            const bool isIsSw = (g_tgRecords.equipIsSword && (eqData40 == g_tgRecords.equipIsSword || eqData48 == g_tgRecords.equipIsSword));
            const bool isSickle = (g_tgRecords.equipSickleChain && (eqData40 == g_tgRecords.equipSickleChain || eqData48 == g_tgRecords.equipSickleChain));
            const bool isSulSw = (g_tgRecords.equipSulSword && (eqData40 == g_tgRecords.equipSulSword || eqData48 == g_tgRecords.equipSulSword));
            const bool isHelmHm = (g_tgRecords.equipHelmHammer && (eqData40 == g_tgRecords.equipHelmHammer || eqData48 == g_tgRecords.equipHelmHammer));
            const bool isSauronMace = (g_tgRecords.equipSauronMace && (eqData40 == g_tgRecords.equipSauronMace || eqData48 == g_tgRecords.equipSauronMace));
            if (isWhip)
                hasMeleeWhip = true;
            if (isMace)
                hasWkMace = true;
            if (isIsSw && outHasIsSword)
                *outHasIsSword = true;
            if (isSickle && outHasSickle)
                *outHasSickle = true;
            if (isSulSw && outHasSulSword)
                *outHasSulSword = true;
            if (isHelmHm && outHasHelmHammer)
                *outHasHelmHammer = true;
            if (isSauronMace && outHasSauronMace)
                *outHasSauronMace = true;
            hasAnySlot = true;
            if (!summary.empty())
                summary += ",";
            summary += "p" + std::to_string(i) + ":L" + std::to_string(layer);
            if (isWhip)
                summary += "(Whip)";
            else if (isMace)
                summary += "(WKMace)";
            else if (isIsSw)
                summary += "(IsSword)";
            else if (isSickle)
                summary += "(Sickle)";
            else if (isSulSw)
                summary += "(SulSword)";
            else if (isHelmHm)
                summary += "(HelmHammer)";
            else if (isSauronMace)
                summary += "(SauronMace)";
        }

        for (std::size_t i = 0; i < 15; ++i)
        {
            Address itemInst = 0;
            if (!Read(inv + 0x50 + i * sizeof(Address), itemInst) || !itemInst || !IsReadable(itemInst, 0x110))
                continue;
            ++count;
            std::uint8_t layer = 0;
            Address eqData40 = 0;
            Address eqItemData = 0;
            Read(itemInst + 0x100, layer);
            Read(itemInst + 0x40, eqData40);
            Read(itemInst + 0x48, eqItemData);
            const bool isWhip = (g_tgRecords.equipWhip && (eqData40 == g_tgRecords.equipWhip || eqItemData == g_tgRecords.equipWhip));
            const bool isMace = (g_tgRecords.equipWkMace && (eqData40 == g_tgRecords.equipWkMace || eqItemData == g_tgRecords.equipWkMace));
            const bool isIsSw = (g_tgRecords.equipIsSword && (eqData40 == g_tgRecords.equipIsSword || eqItemData == g_tgRecords.equipIsSword));
            const bool isSickle = (g_tgRecords.equipSickleChain && (eqData40 == g_tgRecords.equipSickleChain || eqItemData == g_tgRecords.equipSickleChain));
            const bool isSulSw = (g_tgRecords.equipSulSword && (eqData40 == g_tgRecords.equipSulSword || eqItemData == g_tgRecords.equipSulSword));
            const bool isHelmHm = (g_tgRecords.equipHelmHammer && (eqData40 == g_tgRecords.equipHelmHammer || eqItemData == g_tgRecords.equipHelmHammer));
            const bool isSauronMace = (g_tgRecords.equipSauronMace && (eqData40 == g_tgRecords.equipSauronMace || eqItemData == g_tgRecords.equipSauronMace));
            if (isWhip)
                hasMeleeWhip = true;
            if (isMace)
                hasWkMace = true;
            if (isIsSw && outHasIsSword)
                *outHasIsSword = true;
            if (isSickle && outHasSickle)
                *outHasSickle = true;
            if (isSulSw && outHasSulSword)
                *outHasSulSword = true;
            if (isHelmHm && outHasHelmHammer)
                *outHasHelmHammer = true;
            if (isSauronMace && outHasSauronMace)
                *outHasSauronMace = true;
            if (i == 0 || isWhip || isMace || isIsSw || isSickle || isSulSw || isHelmHm || isSauronMace)
                hasAnySlot = true;
            if (!summary.empty())
                summary += ",";
            summary += "s" + std::to_string(i) + ":L" + std::to_string(layer);
            if (isWhip)
                summary += "(Whip)";
            else if (isMace)
                summary += "(WKMace)";
            else if (isIsSw)
                summary += "(IsSword)";
            else if (isSickle)
                summary += "(Sickle)";
            else if (isSulSw)
                summary += "(SulSword)";
            else if (isHelmHm)
                summary += "(HelmHammer)";
            else if (isSauronMace)
                summary += "(SauronMace)";
        }
        if (outSlotCount)
            *outSlotCount = count;
        return summary.empty() ? "empty" : summary;
    }

    bool HasPassiveItemSafe(Address inv, Address itemRec)
    {
        if (!inv || !itemRec)
            return false;
        Address begin = 0, end = 0;
        if (!Read(inv + 0xE0, begin) || !Read(inv + 0xE8, end) || !begin || end <= begin)
            return false;
        const std::size_t count = (end - begin) / sizeof(Address);
        if (count > 512)
            return false;
        for (std::size_t i = 0; i < count; ++i)
        {
            Address cur = 0;
            if (Read(begin + i * sizeof(Address), cur) && cur == itemRec)
                return true;
        }
        return false;
    }

    int ErasePassiveInvItem(Address inv, Address itemRec)
    {
        if (!inv || !itemRec)
            return 0;
        Address begin = 0, end = 0;
        if (!Read(inv + 0xE0, begin) || !Read(inv + 0xE8, end) || !begin || end <= begin)
            return 0;
        const std::size_t count = (end - begin) / sizeof(Address);
        if (count == 0 || count > 512 || !IsReadable(begin, count * sizeof(Address)))
            return 0;

        int removed = 0;
        Address* arr = reinterpret_cast<Address*>(begin);
        std::size_t writeIdx = 0;
        for (std::size_t readIdx = 0; readIdx < count; ++readIdx)
        {
            if (arr[readIdx] == itemRec)
            {
                ++removed;
                continue;
            }
            if (writeIdx != readIdx)
                arr[writeIdx] = arr[readIdx];
            ++writeIdx;
        }
        if (removed > 0)
        {
            const Address newEnd = begin + writeIdx * sizeof(Address);
            WriteProtected(inv + 0xE8, newEnd);
        }
        return removed;
    }

    bool IsWkMissingAnyItem(Address fm, bool& hasBrokenOrLegacy)
    {
        hasBrokenOrLegacy = false;
        if (!fm || !IsReadable(fm, 0x528))
            return false;
        bool hasWkMace = false;
        const Address inv = fm + FmOffset::Inventory;
        for (std::size_t i = 0; i < 10 && !hasWkMace; ++i)
        {
            Address itemInst = 0;
            if (!Read(inv + i * sizeof(Address), itemInst) || !itemInst || !IsReadable(itemInst, 0x110))
                continue;
            Address eq40 = 0, eq48 = 0;
            Read(itemInst + 0x40, eq40);
            Read(itemInst + 0x48, eq48);
            if (g_tgRecords.equipWkMace && (eq40 == g_tgRecords.equipWkMace || eq48 == g_tgRecords.equipWkMace))
                hasWkMace = true;
        }
        for (std::size_t i = 0; i < 15 && !hasWkMace; ++i)
        {
            Address itemInst = 0;
            if (!Read(inv + 0x50 + i * sizeof(Address), itemInst) || !itemInst || !IsReadable(itemInst, 0x110))
                continue;
            Address eq40 = 0, eq48 = 0;
            Read(itemInst + 0x40, eq40);
            Read(itemInst + 0x48, eq48);
            if (g_tgRecords.equipWkMace && (eq40 == g_tgRecords.equipWkMace || eq48 == g_tgRecords.equipWkMace))
                hasWkMace = true;
        }
        if ((g_tgRecords.itemIAmWk && HasPassiveItemSafe(inv, g_tgRecords.itemIAmWk)) ||
            (g_tgRecords.itemBrokenEvent && HasPassiveItemSafe(inv, g_tgRecords.itemBrokenEvent)))
        {
            hasBrokenOrLegacy = true;
        }
        return !hasWkMace;
    }

    bool IsIsMissingAnyItem(Address fm, bool& hasBrokenOrLegacy)
    {
        hasBrokenOrLegacy = false;
        if (!fm || !IsReadable(fm, 0x528))
            return false;
        bool hasIsSword = false;
        const Address inv = fm + FmOffset::Inventory;
        for (std::size_t i = 0; i < 10 && !hasIsSword; ++i)
        {
            Address itemInst = 0;
            if (!Read(inv + i * sizeof(Address), itemInst) || !itemInst || !IsReadable(itemInst, 0x110))
                continue;
            Address eq40 = 0, eq48 = 0;
            Read(itemInst + 0x40, eq40);
            Read(itemInst + 0x48, eq48);
            if (g_tgRecords.equipIsSword && (eq40 == g_tgRecords.equipIsSword || eq48 == g_tgRecords.equipIsSword))
                hasIsSword = true;
        }
        for (std::size_t i = 0; i < 15 && !hasIsSword; ++i)
        {
            Address itemInst = 0;
            if (!Read(inv + 0x50 + i * sizeof(Address), itemInst) || !itemInst || !IsReadable(itemInst, 0x110))
                continue;
            Address eq40 = 0, eq48 = 0;
            Read(itemInst + 0x40, eq40);
            Read(itemInst + 0x48, eq48);
            if (g_tgRecords.equipIsSword && (eq40 == g_tgRecords.equipIsSword || eq48 == g_tgRecords.equipIsSword))
                hasIsSword = true;
        }
        if ((g_tgRecords.itemIAmIsildur && HasPassiveItemSafe(inv, g_tgRecords.itemIAmIsildur)) ||
            (g_tgRecords.itemBrokenEvent && HasPassiveItemSafe(inv, g_tgRecords.itemBrokenEvent)))
        {
            hasBrokenOrLegacy = true;
        }
        return !hasIsSword;
    }

    bool IsSistersMissingAnyItem(Address fm, bool& hasBrokenOrLegacy)
    {
        hasBrokenOrLegacy = false;
        if (!fm || !IsReadable(fm, 0x528))
            return false;
        bool hasSickle = false;
        const Address inv = fm + FmOffset::Inventory;
        for (std::size_t i = 0; i < 10 && !hasSickle; ++i)
        {
            Address itemInst = 0;
            if (!Read(inv + i * sizeof(Address), itemInst) || !itemInst || !IsReadable(itemInst, 0x110))
                continue;
            Address eq40 = 0, eq48 = 0;
            Read(itemInst + 0x40, eq40);
            Read(itemInst + 0x48, eq48);
            if (g_tgRecords.equipSickleChain && (eq40 == g_tgRecords.equipSickleChain || eq48 == g_tgRecords.equipSickleChain))
                hasSickle = true;
        }
        for (std::size_t i = 0; i < 15 && !hasSickle; ++i)
        {
            Address itemInst = 0;
            if (!Read(inv + 0x50 + i * sizeof(Address), itemInst) || !itemInst || !IsReadable(itemInst, 0x110))
                continue;
            Address eq40 = 0, eq48 = 0;
            Read(itemInst + 0x40, eq40);
            Read(itemInst + 0x48, eq48);
            if (g_tgRecords.equipSickleChain && (eq40 == g_tgRecords.equipSickleChain || eq48 == g_tgRecords.equipSickleChain))
                hasSickle = true;
        }
        if ((g_tgRecords.itemIAmNazgulGeneric && HasPassiveItemSafe(inv, g_tgRecords.itemIAmNazgulGeneric)) ||
            (g_tgRecords.itemBrokenEvent && HasPassiveItemSafe(inv, g_tgRecords.itemBrokenEvent)))
        {
            hasBrokenOrLegacy = true;
        }
        return !hasSickle;
    }

    bool IsSuladanMissingAnyItem(Address fm, bool& hasBrokenOrLegacy)
    {
        hasBrokenOrLegacy = false;
        if (!fm || !IsReadable(fm, 0x528))
            return false;
        bool hasSulSword = false;
        const Address inv = fm + FmOffset::Inventory;
        for (std::size_t i = 0; i < 10 && !hasSulSword; ++i)
        {
            Address itemInst = 0;
            if (!Read(inv + i * sizeof(Address), itemInst) || !itemInst || !IsReadable(itemInst, 0x110))
                continue;
            Address eq40 = 0, eq48 = 0;
            Read(itemInst + 0x40, eq40);
            Read(itemInst + 0x48, eq48);
            if (g_tgRecords.equipSulSword && (eq40 == g_tgRecords.equipSulSword || eq48 == g_tgRecords.equipSulSword))
                hasSulSword = true;
        }
        for (std::size_t i = 0; i < 15 && !hasSulSword; ++i)
        {
            Address itemInst = 0;
            if (!Read(inv + 0x50 + i * sizeof(Address), itemInst) || !itemInst || !IsReadable(itemInst, 0x110))
                continue;
            Address eq40 = 0, eq48 = 0;
            Read(itemInst + 0x40, eq40);
            Read(itemInst + 0x48, eq48);
            if (g_tgRecords.equipSulSword && (eq40 == g_tgRecords.equipSulSword || eq48 == g_tgRecords.equipSulSword))
                hasSulSword = true;
        }
        if ((g_tgRecords.itemIAmSuladan && HasPassiveItemSafe(inv, g_tgRecords.itemIAmSuladan)) ||
            (g_tgRecords.itemBrokenEvent && HasPassiveItemSafe(inv, g_tgRecords.itemBrokenEvent)))
        {
            hasBrokenOrLegacy = true;
        }
        return !hasSulSword;
    }

    bool IsHelmMissingAnyItem(Address fm, bool& hasBrokenOrLegacy)
    {
        hasBrokenOrLegacy = false;
        if (!fm || !IsReadable(fm, 0x528))
            return false;
        bool hasHelmHammer = false;
        const Address inv = fm + FmOffset::Inventory;
        for (std::size_t i = 0; i < 10 && !hasHelmHammer; ++i)
        {
            Address itemInst = 0;
            if (!Read(inv + i * sizeof(Address), itemInst) || !itemInst || !IsReadable(itemInst, 0x110))
                continue;
            Address eq40 = 0, eq48 = 0;
            Read(itemInst + 0x40, eq40);
            Read(itemInst + 0x48, eq48);
            if (g_tgRecords.equipHelmHammer && (eq40 == g_tgRecords.equipHelmHammer || eq48 == g_tgRecords.equipHelmHammer))
                hasHelmHammer = true;
        }
        for (std::size_t i = 0; i < 15 && !hasHelmHammer; ++i)
        {
            Address itemInst = 0;
            if (!Read(inv + 0x50 + i * sizeof(Address), itemInst) || !itemInst || !IsReadable(itemInst, 0x110))
                continue;
            Address eq40 = 0, eq48 = 0;
            Read(itemInst + 0x40, eq40);
            Read(itemInst + 0x48, eq48);
            if (g_tgRecords.equipHelmHammer && (eq40 == g_tgRecords.equipHelmHammer || eq48 == g_tgRecords.equipHelmHammer))
                hasHelmHammer = true;
        }
        if ((g_tgRecords.itemIAmHelm && HasPassiveItemSafe(inv, g_tgRecords.itemIAmHelm)) ||
            (g_tgRecords.itemBrokenEvent && HasPassiveItemSafe(inv, g_tgRecords.itemBrokenEvent)))
        {
            hasBrokenOrLegacy = true;
        }
        return !hasHelmHammer;
    }

    bool IsSauronWarMissingAnyItem(Address fm, bool& hasBrokenOrLegacy)
    {
        hasBrokenOrLegacy = false;
        if (!fm || !IsReadable(fm, 0x528))
            return false;
        bool hasSauronMace = false;
        const Address inv = fm + FmOffset::Inventory;
        for (std::size_t i = 0; i < 10 && !hasSauronMace; ++i)
        {
            Address itemInst = 0;
            if (!Read(inv + i * sizeof(Address), itemInst) || !itemInst || !IsReadable(itemInst, 0x110))
                continue;
            Address eq40 = 0, eq48 = 0;
            Read(itemInst + 0x40, eq40);
            Read(itemInst + 0x48, eq48);
            if (g_tgRecords.equipSauronMace && (eq40 == g_tgRecords.equipSauronMace || eq48 == g_tgRecords.equipSauronMace))
                hasSauronMace = true;
        }
        for (std::size_t i = 0; i < 15 && !hasSauronMace; ++i)
        {
            Address itemInst = 0;
            if (!Read(inv + 0x50 + i * sizeof(Address), itemInst) || !itemInst || !IsReadable(itemInst, 0x110))
                continue;
            Address eq40 = 0, eq48 = 0;
            Read(itemInst + 0x40, eq40);
            Read(itemInst + 0x48, eq48);
            if (g_tgRecords.equipSauronMace && (eq40 == g_tgRecords.equipSauronMace || eq48 == g_tgRecords.equipSauronMace))
                hasSauronMace = true;
        }
        if (g_tgRecords.itemBrokenEvent && HasPassiveItemSafe(inv, g_tgRecords.itemBrokenEvent))
            hasBrokenOrLegacy = true;
        // v0.11.3-dev: Do NOT retry I_Am_Nazgul_Sauron_War (0x6E400802) in FactionScan (fnAddItem always returns false);
        // it stays preserved in InventorySetup [0x48D0004D] for spawn-time playbook loading.
        return !hasSauronMace;
    }

    void GetAnnatarEquippedFlags(Address fm, bool& outHasSword, bool& outHasHair)
    {
        outHasSword = false;
        outHasHair = false;
        if (!fm || !IsReadable(fm, 0x528))
            return;
        const Address inv = fm + FmOffset::Inventory;
        auto checkSlot = [&](Address slotAddr)
        {
            Address itemInst = 0;
            if (!Read(slotAddr, itemInst) || !itemInst || !IsReadable(itemInst, 0x110))
                return;
            Address eq40 = 0, eq48 = 0;
            Read(itemInst + 0x40, eq40);
            Read(itemInst + 0x48, eq48);
            if (!outHasSword &&
                ((g_tgRecords.equipAnnatarSword && (eq40 == g_tgRecords.equipAnnatarSword || eq48 == g_tgRecords.equipAnnatarSword)) ||
                 (g_tgRecords.itemAnnatarSword && (eq40 == g_tgRecords.itemAnnatarSword || eq48 == g_tgRecords.itemAnnatarSword))))
            {
                outHasSword = true;
            }
            if (!outHasHair &&
                ((g_tgRecords.armorAnnatarHair && (eq40 == g_tgRecords.armorAnnatarHair || eq48 == g_tgRecords.armorAnnatarHair)) ||
                 (g_tgRecords.itemAnnatarHair && (eq40 == g_tgRecords.itemAnnatarHair || eq48 == g_tgRecords.itemAnnatarHair))))
            {
                outHasHair = true;
            }
        };
        for (std::size_t i = 0; i < 10 && !(outHasSword && outHasHair); ++i)
            checkSlot(inv + i * sizeof(Address));
        for (std::size_t i = 0; i < 15 && !(outHasSword && outHasHair); ++i)
            checkSlot(inv + 0x50 + i * sizeof(Address));
        if (!outHasSword && g_tgRecords.itemAnnatarSword && HasPassiveItemSafe(inv, g_tgRecords.itemAnnatarSword))
            outHasSword = true;
        if (!outHasHair && g_tgRecords.itemAnnatarHair && HasPassiveItemSafe(inv, g_tgRecords.itemAnnatarHair))
            outHasHair = true;
    }

    bool IsAnnatarMissingAnyItem(Address fm, bool& hasBrokenOrLegacy)
    {
        hasBrokenOrLegacy = false;
        if (!fm || !IsReadable(fm, 0x528))
            return false;
        const Address inv = fm + FmOffset::Inventory;
        if (g_tgRecords.itemBrokenEvent && HasPassiveItemSafe(inv, g_tgRecords.itemBrokenEvent))
            hasBrokenOrLegacy = true;
        bool hasSword = false, hasHair = false;
        GetAnnatarEquippedFlags(fm, hasSword, hasHair);
        return (!hasSword || !hasHair);
    }

    bool HasBaranorSwordSafe(Address fm)
    {
        if (!fm || !g_tgRecords.itemBaranorSword || !IsReadable(fm, 0x528))
            return false;
        const Address inv = fm + FmOffset::Inventory;
        if (HasPassiveItemSafe(inv, g_tgRecords.itemBaranorSword))
            return true;
        for (std::size_t i = 0; i < 10; ++i)
        {
            Address itemInst = 0;
            if (!Read(inv + i * sizeof(Address), itemInst) || !itemInst || !IsReadable(itemInst, 0x110))
                continue;
            Address eq40 = 0, eq48 = 0;
            Read(itemInst + 0x40, eq40);
            Read(itemInst + 0x48, eq48);
            if (eq40 == g_tgRecords.itemBaranorSword || eq48 == g_tgRecords.itemBaranorSword)
                return true;
        }
        return false;
    }

    bool HasIdrilSwordSafe(Address fm)
    {
        if (!fm || !g_tgRecords.itemIdrilSword || !IsReadable(fm, 0x528))
            return false;
        const Address inv = fm + FmOffset::Inventory;
        if (HasPassiveItemSafe(inv, g_tgRecords.itemIdrilSword))
            return true;
        for (std::size_t i = 0; i < 10; ++i)
        {
            Address itemInst = 0;
            if (!Read(inv + i * sizeof(Address), itemInst) || !itemInst || !IsReadable(itemInst, 0x110))
                continue;
            Address eq40 = 0, eq48 = 0;
            Read(itemInst + 0x40, eq40);
            Read(itemInst + 0x48, eq48);
            if (eq40 == g_tgRecords.itemIdrilSword || eq48 == g_tgRecords.itemIdrilSword)
                return true;
        }
        return false;
    }

    bool HasCastamirSwordSafe(Address fm)
    {
        if (!fm || !g_tgRecords.itemCastamirSword || !IsReadable(fm, 0x528))
            return false;
        const Address inv = fm + FmOffset::Inventory;
        if (HasPassiveItemSafe(inv, g_tgRecords.itemCastamirSword))
            return true;
        for (std::size_t i = 0; i < 10; ++i)
        {
            Address itemInst = 0;
            if (!Read(inv + i * sizeof(Address), itemInst) || !itemInst || !IsReadable(itemInst, 0x110))
                continue;
            Address eq40 = 0, eq48 = 0;
            Read(itemInst + 0x40, eq40);
            Read(itemInst + 0x48, eq48);
            if (eq40 == g_tgRecords.itemCastamirSword || eq48 == g_tgRecords.itemCastamirSword)
                return true;
        }
        return false;
    }

    void InspectAndEnsureBossInventory(Address fm, const char* tag, bool ensureWeapon)
    {
        Address charRec = 0;
        Read(fm + FmOffset::CharacterRecord, charRec);
        const bool isWk = (g_tgRecords.charWitchKing && charRec == g_tgRecords.charWitchKing);
        const bool isIs = (g_tgRecords.charIsildur && charRec == g_tgRecords.charIsildur);
        const bool isSis = ((g_tgRecords.charTwin1 && charRec == g_tgRecords.charTwin1) ||
                            (g_tgRecords.charTwin2 && charRec == g_tgRecords.charTwin2));
        const bool isSul = (g_tgRecords.charSuladan && charRec == g_tgRecords.charSuladan);
        const bool isHelm = (g_tgRecords.charHelm && charRec == g_tgRecords.charHelm);
        const bool isSauronWar = (g_tgRecords.charSauronWar && charRec == g_tgRecords.charSauronWar);
        const bool isAnnatar = (g_tgRecords.charAnnatar && charRec == g_tgRecords.charAnnatar);
        const bool isBaranor = (g_tgRecords.charBaranor && charRec == g_tgRecords.charBaranor);
        const bool isIdril = (g_tgRecords.charIdril && charRec == g_tgRecords.charIdril);
        const bool isCastamir = (g_tgRecords.charCastamir && charRec == g_tgRecords.charCastamir);
        const Address inv = fm + FmOffset::Inventory;

        if (isCastamir)
        {
            int cPurged = 0;
            if (g_tgRecords.itemBrokenEvent)
                cPurged += ErasePassiveInvItem(inv, g_tgRecords.itemBrokenEvent);
            if (g_tgRecords.itemCastamirInfBleed)
                cPurged += ErasePassiveInvItem(inv, g_tgRecords.itemCastamirInfBleed);
            bool hasCSword = HasCastamirSwordSafe(fm);
            int cExtraAdded = 0, cExtraAlready = 0;
            auto fnAddItem = ResolveFn<bool(__fastcall*)(void*, void*, void*, std::uint8_t, void*)>(Rva::AddInvItem);
            Address smc = 0;
            Read(fm + FmOffset::SMCStorage, smc);
            if (ensureWeapon && !hasCSword && g_tgRecords.itemCastamirSword && fnAddItem && smc)
            {
                fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemCastamirSword), 6, reinterpret_cast<void*>(smc));
                hasCSword = HasCastamirSwordSafe(fm);
            }
            if (fnAddItem && smc && g_tgRecords.castamirExtraItemCount > 0)
            {
                for (std::size_t ci = 0; ci < g_tgRecords.castamirExtraItemCount; ++ci)
                {
                    const Address reqItem = g_tgRecords.castamirExtraItems[ci];
                    if (!reqItem)
                        continue;
                    if (HasPassiveItemSafe(inv, reqItem))
                        ++cExtraAlready;
                    else if (fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(reqItem), 6, reinterpret_cast<void*>(smc)))
                        ++cExtraAdded;
                }
            }
            CF_LOG_VERBOSE(
                "Captain Forms: [CASTAMIR-INV] tag=%s fm=0x%llx hasSword=%d smc=%d already=%d purged=%d extraAdded=%d",
                tag ? tag : "?",
                static_cast<unsigned long long>(fm),
                hasCSword ? 1 : 0,
                smc ? 1 : 0,
                cExtraAlready,
                cPurged,
                cExtraAdded);
            return;
        }

        if (isIdril)
        {
            int idPurged = 0;
            if (g_tgRecords.itemBrokenEvent)
                idPurged += ErasePassiveInvItem(inv, g_tgRecords.itemBrokenEvent);
            if (g_tgRecords.itemIdrilInfBleed)
                idPurged += ErasePassiveInvItem(inv, g_tgRecords.itemIdrilInfBleed);
            bool hasIdSword = HasIdrilSwordSafe(fm);
            int idExtraAdded = 0, idExtraAlready = 0;
            auto fnAddItem = ResolveFn<bool(__fastcall*)(void*, void*, void*, std::uint8_t, void*)>(Rva::AddInvItem);
            Address smc = 0;
            Read(fm + FmOffset::SMCStorage, smc);
            if (ensureWeapon && !hasIdSword && g_tgRecords.itemIdrilSword && fnAddItem && smc)
            {
                fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemIdrilSword), 6, reinterpret_cast<void*>(smc));
                hasIdSword = HasIdrilSwordSafe(fm);
            }
            if (fnAddItem && smc && g_tgRecords.itemIdrilHair && !HasPassiveItemSafe(inv, g_tgRecords.itemIdrilHair))
                fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemIdrilHair), 6, reinterpret_cast<void*>(smc));
            if (fnAddItem && smc && g_tgRecords.idrilExtraItemCount > 0)
            {
                for (std::size_t ii = 0; ii < g_tgRecords.idrilExtraItemCount; ++ii)
                {
                    const Address reqItem = g_tgRecords.idrilExtraItems[ii];
                    if (!reqItem)
                        continue;
                    if (HasPassiveItemSafe(inv, reqItem))
                        ++idExtraAlready;
                    else if (fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(reqItem), 6, reinterpret_cast<void*>(smc)))
                        ++idExtraAdded;
                }
            }
            CF_LOG_VERBOSE(
                "Captain Forms: [IDRIL-INV] tag=%s fm=0x%llx hasSword=%d smc=%d already=%d purged=%d extraAdded=%d",
                tag ? tag : "?",
                static_cast<unsigned long long>(fm),
                hasIdSword ? 1 : 0,
                smc ? 1 : 0,
                idExtraAlready,
                idPurged,
                idExtraAdded);
            return;
        }

        if (isBaranor)
        {
            int barPurged = 0;
            if (g_tgRecords.itemBrokenEvent)
                barPurged += ErasePassiveInvItem(inv, g_tgRecords.itemBrokenEvent);
            bool hasBarSword = HasBaranorSwordSafe(fm);
            int barExtraAdded = 0, barExtraAlready = 0;
            auto fnAddItem = ResolveFn<bool(__fastcall*)(void*, void*, void*, std::uint8_t, void*)>(Rva::AddInvItem);
            Address smc = 0;
            Read(fm + FmOffset::SMCStorage, smc);
            if (ensureWeapon && !hasBarSword && g_tgRecords.itemBaranorSword && fnAddItem && smc)
            {
                fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemBaranorSword), 6, reinterpret_cast<void*>(smc));
                hasBarSword = HasBaranorSwordSafe(fm);
            }
            if (fnAddItem && smc && g_tgRecords.baranorExtraItemCount > 0)
            {
                for (std::size_t bi = 0; bi < g_tgRecords.baranorExtraItemCount; ++bi)
                {
                    const Address reqItem = g_tgRecords.baranorExtraItems[bi];
                    if (!reqItem)
                        continue;
                    if (HasPassiveItemSafe(inv, reqItem))
                    {
                        ++barExtraAlready;
                    }
                    else if (fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(reqItem), 6, reinterpret_cast<void*>(smc)))
                    {
                        ++barExtraAdded;
                    }
                }
            }
            CF_LOG_VERBOSE(
                "Captain Forms: [BARANOR-INV] tag=%s fm=0x%llx hasSword=%d smc=%d already=%d purged=%d extraAdded=%d",
                tag ? tag : "?",
                static_cast<unsigned long long>(fm),
                hasBarSword ? 1 : 0,
                smc ? 1 : 0,
                barExtraAlready,
                barPurged,
                barExtraAdded);
            return;
        }

        bool hasMeleeWhip = false, hasWkMace = false, hasIsSword = false, hasSickle = false, hasSulSword = false, hasHelmHammer = false, hasSauronMace = false, hasAnySlot = false;
        int slotCount = 0;
        std::string beforeInv = SummarizeFMInventory(fm, hasMeleeWhip, hasWkMace, hasAnySlot, &slotCount, &hasIsSword, &hasSickle, &hasSulSword, &hasHelmHammer, &hasSauronMace);
        bool hasAnnSword = false, hasAnnHair = false;
        if (isAnnatar)
            GetAnnatarEquippedFlags(fm, hasAnnSword, hasAnnHair);

        int purgedCount = 0;
        if (isSauronWar || isAnnatar)
        {
            // CRITICAL: Never purge I_Am_Nazgul_Sauron_War (0x6E400802) or I_Am_Nazgul_Sauron_Fair (0x6E400896);
            // kept in InventorySetup for spawn-time playbook loading.
            if (g_tgRecords.itemBrokenEvent)
                purgedCount += ErasePassiveInvItem(inv, g_tgRecords.itemBrokenEvent);
        }
        else if (isWk)
        {
            // Never allow I_Am_Nazgul_WitchKing (deadlocks VS_Biped_Default vs Orcs) or EventItem_I_Am_Broken on allied WK
            if (g_tgRecords.itemIAmWk)
                purgedCount += ErasePassiveInvItem(inv, g_tgRecords.itemIAmWk);
            if (g_tgRecords.itemBrokenEvent)
                purgedCount += ErasePassiveInvItem(inv, g_tgRecords.itemBrokenEvent);
        }
        else if (isIs)
        {
            if (g_tgRecords.itemIAmIsildur)
                purgedCount += ErasePassiveInvItem(inv, g_tgRecords.itemIAmIsildur);
            if (g_tgRecords.itemBrokenEvent)
                purgedCount += ErasePassiveInvItem(inv, g_tgRecords.itemBrokenEvent);
        }
        else if (isSis)
        {
            if (g_tgRecords.itemIAmNazgulGeneric)
                purgedCount += ErasePassiveInvItem(inv, g_tgRecords.itemIAmNazgulGeneric);
            if (g_tgRecords.itemBrokenEvent)
                purgedCount += ErasePassiveInvItem(inv, g_tgRecords.itemBrokenEvent);
        }
        else if (isSul)
        {
            if (g_tgRecords.itemIAmSuladan)
                purgedCount += ErasePassiveInvItem(inv, g_tgRecords.itemIAmSuladan);
            if (g_tgRecords.itemBrokenEvent)
                purgedCount += ErasePassiveInvItem(inv, g_tgRecords.itemBrokenEvent);
        }
        else if (isHelm)
        {
            if (g_tgRecords.itemIAmHelm)
                purgedCount += ErasePassiveInvItem(inv, g_tgRecords.itemIAmHelm);
            if (g_tgRecords.itemBrokenEvent)
                purgedCount += ErasePassiveInvItem(inv, g_tgRecords.itemBrokenEvent);
        }

        const bool hasTargetWeapon = isAnnatar ? (hasAnnSword && hasAnnHair) : (isSauronWar ? hasSauronMace : (isHelm ? hasHelmHammer : (isSul ? hasSulSword : (isSis ? hasSickle : (isIs ? hasIsSword : (isWk ? hasWkMace : hasMeleeWhip))))));
        const bool needWkExtras = (isWk && (!hasAnySlot || !hasWkMace));
        const bool needIsExtras = (isIs && (!hasAnySlot || !hasIsSword));
        const bool needSisExtras = (isSis && (!hasAnySlot || !hasSickle));
        const bool needSulExtras = (isSul && (!hasAnySlot || !hasSulSword));
        const bool needHelmExtras = (isHelm && (!hasAnySlot || !hasHelmHammer));

        bool addPrimaryOk = false, addSecondaryOk = false, addExtraOk = false, attemptedAdd = false;
        if (ensureWeapon && (!hasTargetWeapon || needWkExtras || needIsExtras || needSisExtras || needSulExtras || needHelmExtras))
        {
            auto fnAddItem = ResolveFn<bool(__fastcall*)(void*, void*, void*, std::uint8_t, void*)>(Rva::AddInvItem);
            Address smc = 0;
            Read(fm + FmOffset::SMCStorage, smc);
            if (fnAddItem && smc)
            {
                if (isAnnatar)
                {
                    if (!hasAnnSword && g_tgRecords.itemAnnatarSword)
                    {
                        attemptedAdd = true;
                        addPrimaryOk = fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemAnnatarSword), 6, reinterpret_cast<void*>(smc));
                    }
                    if (!hasAnnHair && g_tgRecords.itemAnnatarHair)
                    {
                        attemptedAdd = true;
                        if (fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemAnnatarHair), 6, reinterpret_cast<void*>(smc)))
                            addSecondaryOk = true;
                    }
                }
                else if (isSauronWar)
                {
                    if (!hasSauronMace && g_tgRecords.itemSauronMace)
                    {
                        attemptedAdd = true;
                        addPrimaryOk = fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemSauronMace), 6, reinterpret_cast<void*>(smc));
                    }
                }
                else if (isHelm)
                {
                    if (!hasHelmHammer && g_tgRecords.itemHelmHammer)
                    {
                        attemptedAdd = true;
                        addPrimaryOk = fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemHelmHammer), 6, reinterpret_cast<void*>(smc));
                    }
                    if (needHelmExtras)
                    {
                        if (g_tgRecords.itemWkCurse)
                        {
                            attemptedAdd = true;
                            if (fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemWkCurse), 6, reinterpret_cast<void*>(smc)))
                                addSecondaryOk = true;
                        }
                        if (g_tgRecords.itemWkCurseCantPath)
                        {
                            attemptedAdd = true;
                            if (fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemWkCurseCantPath), 6, reinterpret_cast<void*>(smc)))
                                addExtraOk = true;
                        }
                    }
                }
                else if (isSul)
                {
                    if (!hasSulSword && g_tgRecords.itemSulSword)
                    {
                        attemptedAdd = true;
                        addPrimaryOk = fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemSulSword), 6, reinterpret_cast<void*>(smc));
                    }
                    if (needSulExtras && g_tgRecords.itemWkCurseCantPath)
                    {
                        attemptedAdd = true;
                        if (fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemWkCurseCantPath), 6, reinterpret_cast<void*>(smc)))
                            addSecondaryOk = true;
                    }
                }
                else if (isSis)
                {
                    if (!hasSickle && g_tgRecords.itemSickleChain)
                    {
                        attemptedAdd = true;
                        addPrimaryOk = fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemSickleChain), 6, reinterpret_cast<void*>(smc));
                    }
                    if (needSisExtras)
                    {
                        if (g_tgRecords.itemWkCurseFar)
                        {
                            attemptedAdd = true;
                            if (fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemWkCurseFar), 6, reinterpret_cast<void*>(smc)))
                                addSecondaryOk = true;
                        }
                        if (g_tgRecords.itemWkCurse)
                        {
                            attemptedAdd = true;
                            if (fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemWkCurse), 6, reinterpret_cast<void*>(smc)))
                                addExtraOk = true;
                        }
                        if (g_tgRecords.itemWkCurseCantPath)
                        {
                            attemptedAdd = true;
                            if (fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemWkCurseCantPath), 6, reinterpret_cast<void*>(smc)))
                                addExtraOk = true;
                        }
                    }
                }
                else if (isIs)
                {
                    if (!hasIsSword && g_tgRecords.itemIsSword)
                    {
                        attemptedAdd = true;
                        addPrimaryOk = fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemIsSword), 6, reinterpret_cast<void*>(smc));
                    }
                    if (needIsExtras)
                    {
                        if (g_tgRecords.itemIsFinalBattle)
                        {
                            attemptedAdd = true;
                            if (fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemIsFinalBattle), 6, reinterpret_cast<void*>(smc)))
                                addSecondaryOk = true;
                        }
                        if (g_tgRecords.itemIsWarform)
                        {
                            attemptedAdd = true;
                            if (fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemIsWarform), 6, reinterpret_cast<void*>(smc)))
                                addExtraOk = true;
                        }
                        if (g_tgRecords.itemWkCurse)
                        {
                            attemptedAdd = true;
                            if (fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemWkCurse), 6, reinterpret_cast<void*>(smc)))
                                addExtraOk = true;
                        }
                        if (g_tgRecords.itemWkCurseCantPath)
                        {
                            attemptedAdd = true;
                            if (fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemWkCurseCantPath), 6, reinterpret_cast<void*>(smc)))
                                addExtraOk = true;
                        }
                    }
                }
                else if (isWk)
                {
                    if (!hasWkMace && g_tgRecords.itemWkMace)
                    {
                        attemptedAdd = true;
                        addPrimaryOk = fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemWkMace), 6, reinterpret_cast<void*>(smc));
                    }
                    if (needWkExtras)
                    {
                        if (g_tgRecords.itemWkCurse)
                        {
                            attemptedAdd = true;
                            if (fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemWkCurse), 6, reinterpret_cast<void*>(smc)))
                                addSecondaryOk = true;
                        }
                        if (g_tgRecords.itemWkCurseCantPath)
                        {
                            attemptedAdd = true;
                            if (fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemWkCurseCantPath), 6, reinterpret_cast<void*>(smc)))
                                addExtraOk = true;
                        }
                        if (g_tgRecords.itemWkRageAoe)
                        {
                            attemptedAdd = true;
                            if (fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemWkRageAoe), 6, reinterpret_cast<void*>(smc)))
                                addExtraOk = true;
                        }
                    }
                }
                else if (!hasMeleeWhip)
                {
                    attemptedAdd = true;
                    if (g_tgRecords.itemMeleeWhip)
                        addPrimaryOk = fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemMeleeWhip), 6, reinterpret_cast<void*>(smc));
                    if (g_tgRecords.itemRangedWhip)
                        addSecondaryOk = fnAddItem(reinterpret_cast<void*>(inv), reinterpret_cast<void*>(fm), reinterpret_cast<void*>(g_tgRecords.itemRangedWhip), 6, reinterpret_cast<void*>(smc));
                }
            }
        }

        if (attemptedAdd || purgedCount > 0)
        {
            std::string afterInv = SummarizeFMInventory(fm, hasMeleeWhip, hasWkMace, hasAnySlot, nullptr, &hasIsSword, &hasSickle, &hasSulSword, &hasHelmHammer, &hasSauronMace);
            CF_LOG_VERBOSE(
                "Captain Forms: FM+0x50[%s:%s] fm=0x%llx inv=[%s]->[%s] add1=%d add2=%d add3=%d purged=%d",
                isSauronWar ? "SauronWF" : (isHelm ? "Helm" : (isSul ? "Suladan" : (isSis ? "Sisters" : (isIs ? "Isildur" : (isWk ? "WK" : "Balrog"))))),
                tag,
                static_cast<unsigned long long>(fm),
                beforeInv.c_str(),
                afterInv.c_str(),
                addPrimaryOk ? 1 : 0,
                addSecondaryOk ? 1 : 0,
                addExtraOk ? 1 : 0,
                purgedCount);
        }
        else if (tag && std::strcmp(tag, "FactionScan") != 0)
        {
            CF_LOG_VERBOSE(
                "Captain Forms: FM+0x50[%s:%s] fm=0x%llx inv=[%s] (whip=%d wkmace=%d issword=%d sickle=%d sulsword=%d helmhm=%d srnmace=%d)",
                isSauronWar ? "SauronWF" : (isHelm ? "Helm" : (isSul ? "Suladan" : (isSis ? "Sisters" : (isIs ? "Isildur" : (isWk ? "WK" : "Balrog"))))),
                tag,
                static_cast<unsigned long long>(fm),
                beforeInv.c_str(),
                hasMeleeWhip ? 1 : 0,
                hasWkMace ? 1 : 0,
                hasIsSword ? 1 : 0,
                hasSickle ? 1 : 0,
                hasSulSword ? 1 : 0,
                hasHelmHammer ? 1 : 0,
                hasSauronMace ? 1 : 0);
        }
    }

    std::atomic<Address> g_cachedBundleMgr{ 0 };
    std::atomic<bool> g_balrogBundleReady{ false };
    std::atomic<bool> g_wkBundleReady{ false };
    std::atomic<bool> g_isildurBundleReady{ false };
    std::atomic<bool> g_sistersBundleReady{ false };
    std::atomic<bool> g_suladanBundleReady{ false };
    std::atomic<bool> g_helmBundleReady{ false };
    std::atomic<bool> g_sauronWarBundleReady{ false };
    std::atomic<bool> g_annatarBundleReady{ false };
    std::atomic<bool> g_baranorBundleReady{ false };
    std::atomic<bool> g_idrilBundleReady{ false };
    std::atomic<bool> g_castamirBundleReady{ false };
    std::atomic<ULONGLONG> g_lastPreloadPollTick{ 0 };
    std::atomic<bool> g_autoTeleportTickDue{ false };

    void AutoRepairBossFmForSpawn(Address fm, const char* sourceTag);

    bool IsBossFmCleanFast(Address fm)
    {
        if (!fm)
            return false;
        std::lock_guard<std::mutex> lock(g_cleanBossFmMutex);
        for (Address cached : g_cleanRepairedBossFms)
        {
            if (cached == fm)
                return true;
        }
        return false;
    }

    void MarkBossFmClean(Address fm)
    {
        if (!fm)
            return;
        std::lock_guard<std::mutex> lock(g_cleanBossFmMutex);
        for (Address cached : g_cleanRepairedBossFms)
        {
            if (cached == fm)
                return;
        }
        g_cleanRepairedBossFms[g_cleanRepairedBossIdx % g_cleanRepairedBossFms.size()] = fm;
        ++g_cleanRepairedBossIdx;
    }

    void ResetCleanBossFmCache()
    {
        std::lock_guard<std::mutex> lock(g_cleanBossFmMutex);
        g_cleanRepairedBossFms.fill(0);
    }

    bool ShouldEmitPreSpawnDiag(Address key1, Address key2, ULONGLONG cooldownMs)
    {
        if (g_preSpawnDiagLogs.load(std::memory_order_relaxed) >= 24)
            return false;
        struct DiagSlot { Address k1{}; Address k2{}; ULONGLONG tick{}; };
        static std::mutex s_diagMutex;
        static std::array<DiagSlot, 24> s_slots{};
        static std::size_t s_writeIdx = 0;
        const ULONGLONG now = GetTickCount64();
        std::lock_guard<std::mutex> lock(s_diagMutex);
        for (auto& sl : s_slots)
        {
            if (sl.k1 == key1 && sl.k2 == key2)
            {
                if (now - sl.tick < cooldownMs)
                    return false;
                sl.tick = now;
                return (g_preSpawnDiagLogs.fetch_add(1, std::memory_order_relaxed) < 24);
            }
        }
        s_slots[s_writeIdx % s_slots.size()] = { key1, key2, now };
        ++s_writeIdx;
        return (g_preSpawnDiagLogs.fetch_add(1, std::memory_order_relaxed) < 24);
    }

    __declspec(noinline) void TryCopyCStringSafe(Address src, char* dst, std::size_t cap)
    {
        if (!dst || cap == 0)
            return;
        dst[0] = '\0';
        if (!FastPtrOk(reinterpret_cast<const void*>(src)))
            return;
        __try
        {
            const char* s = reinterpret_cast<const char*>(src);
            std::size_t i = 0;
            for (; i + 1 < cap; ++i)
            {
                const char c = s[i];
                if (!c)
                    break;
                dst[i] = (c >= 32 && c < 127) ? c : '?';
            }
            dst[i] = '\0';
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            dst[0] = '\0';
        }
    }

    __declspec(noinline) bool TryReadSpawnerGateInfoSafe(
        void* spawnerCtx,
        char* outName,
        std::size_t outNameCap,
        std::uint8_t& outCurSpawned,
        std::uint8_t& outMaxSpawn,
        std::uint8_t& outFlags4)
    {
        if (outName && outNameCap > 0)
            outName[0] = '\0';
        outCurSpawned = 0;
        outMaxSpawn = 0;
        outFlags4 = 0;
        if (!FastPtrOk(spawnerCtx))
            return false;
        __try
        {
            const Address s = reinterpret_cast<Address>(spawnerCtx);
            const Address namePtr = *reinterpret_cast<const Address*>(s + 0x40);
            if (namePtr)
                TryCopyCStringSafe(namePtr, outName, outNameCap);
            outMaxSpawn = *reinterpret_cast<const std::uint8_t*>(s + 0x1AD);
            outCurSpawned = *reinterpret_cast<const std::uint8_t*>(s + 0x1AE);
            const std::uint8_t b1A8 = *reinterpret_cast<const std::uint8_t*>(s + 0x1A8);
            const std::uint8_t b1A9 = *reinterpret_cast<const std::uint8_t*>(s + 0x1A9);
            const std::uint8_t b1AB = *reinterpret_cast<const std::uint8_t*>(s + 0x1AB);
            const std::uint8_t b1B1 = *reinterpret_cast<const std::uint8_t*>(s + 0x1B1);
            outFlags4 = static_cast<std::uint8_t>((b1A8 ? 1 : 0) | (b1A9 ? 2 : 0) | (b1AB ? 4 : 0) | (b1B1 ? 8 : 0));
            return true;
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            return false;
        }
    }

    bool IsSpawnerInterestingForLog(const char* name, std::uint8_t curSpawned, std::uint8_t maxSpawn)
    {
        if (name && *name)
        {
            std::string s(name);
            if (ContainsInsensitive(s, "assault") ||
                ContainsInsensitive(s, "leader") ||
                ContainsInsensitive(s, "invader") ||
                ContainsInsensitive(s, "supporter") ||
                ContainsInsensitive(s, "captain") ||
                ContainsInsensitive(s, "boss") ||
                ContainsInsensitive(s, "nazgul") ||
                ContainsInsensitive(s, "fort"))
            {
                return true;
            }
        }
        return (maxSpawn == 0 || curSpawned < maxSpawn);
    }

    void ResetMapTransitionState(Address mgrAddr, const char* tag)
    {
        const Address prevMgr = g_cachedBundleMgr.exchange(mgrAddr, std::memory_order_relaxed);
        if (prevMgr == mgrAddr)
            return;

        g_balrogBundleReady.store(false, std::memory_order_relaxed);
        g_wkBundleReady.store(false, std::memory_order_relaxed);
        g_isildurBundleReady.store(false, std::memory_order_relaxed);
        g_sistersBundleReady.store(false, std::memory_order_relaxed);
        g_suladanBundleReady.store(false, std::memory_order_relaxed);
        g_helmBundleReady.store(false, std::memory_order_relaxed);
        g_sauronWarBundleReady.store(false, std::memory_order_relaxed);
        g_annatarBundleReady.store(false, std::memory_order_relaxed);
        g_baranorBundleReady.store(false, std::memory_order_relaxed);
        g_idrilBundleReady.store(false, std::memory_order_relaxed);
        g_castamirBundleReady.store(false, std::memory_order_relaxed);
        g_preloadAttempts.store(0, std::memory_order_relaxed);
        g_lastPreloadPollTick.store(0, std::memory_order_relaxed);
        g_bundlePreloadDone.store(false, std::memory_order_relaxed);
        g_hasLiveTrackedBoss.store(false, std::memory_order_relaxed);
        g_hasTrackedWk.store(false, std::memory_order_relaxed);
        g_preSpawnDiagLogs.store(0, std::memory_order_relaxed);
        g_fortAssaultStartTick.store(0, std::memory_order_relaxed);
        g_siegeSummaryLoggedForMap.store(false, std::memory_order_relaxed);
        g_slotDiagDumpsForMap.store(0, std::memory_order_relaxed);
        g_postFortGameplayTicks.store(0, std::memory_order_relaxed);
        g_lastMissionPtr.store(0, std::memory_order_relaxed);
        g_openWorldPoLoggedForMap.store(false, std::memory_order_relaxed);
        g_poGroupMissLogged.store(false, std::memory_order_relaxed);
        g_siegeLatchedForMap.store(false, std::memory_order_relaxed);
        g_fallbackSpawnedThisMap.store(0, std::memory_order_relaxed);
        g_lastFallbackSpawnTick.store(0, std::memory_order_relaxed);
        {
            std::lock_guard<std::mutex> lock(g_fallbackMutex);
            g_fallbackAttemptedFms.fill(0);
            g_fallbackAttemptIdx = 0;
        }
        ClearAllBossTrackingAtomic();
        g_setMountBlockLogs.store(0, std::memory_order_relaxed);
        ResetCleanBossFmCache();

        const bool wkLoadedNow = (mgrAddr && g_tgRecords.bundleWitchKing && g_origIsBundleLoaded)
            ? g_origIsBundleLoaded(reinterpret_cast<void*>(mgrAddr), reinterpret_cast<void*>(g_tgRecords.bundleWitchKing))
            : false;
        const bool isLoadedNow = (mgrAddr && g_tgRecords.bundleIsildur && g_origIsBundleLoaded)
            ? g_origIsBundleLoaded(reinterpret_cast<void*>(mgrAddr), reinterpret_cast<void*>(g_tgRecords.bundleIsildur))
            : false;
        const bool sisLoadedNow = (mgrAddr && g_tgRecords.bundleSisters && g_origIsBundleLoaded)
            ? g_origIsBundleLoaded(reinterpret_cast<void*>(mgrAddr), reinterpret_cast<void*>(g_tgRecords.bundleSisters))
            : false;
        const bool bgLoadedNow = (mgrAddr && g_tgRecords.bundleBalrog && g_origIsBundleLoaded)
            ? g_origIsBundleLoaded(reinterpret_cast<void*>(mgrAddr), reinterpret_cast<void*>(g_tgRecords.bundleBalrog))
            : false;
        const bool whipLoadedNow = IsWhipDynamicLoaded();
        const bool maceLoadedNow = IsWkMaceDynamicLoaded();
        const bool isSwordLoadedNow = IsIsSwordDynamicLoaded();
        const bool sickleLoadedNow = IsSickleChainDynamicLoaded();
        const bool sulSwordLoadedNow = IsSulSwordDynamicLoaded();
        const bool helmHammerLoadedNow = IsHelmHammerDynamicLoaded();
        const bool sauronMaceLoadedNow = IsSauronMaceDynamicLoaded();
        if (!whipLoadedNow)
            g_whipDyn.loggedReady.store(false, std::memory_order_relaxed);
        if (!maceLoadedNow)
            g_wkMaceDyn.loggedReady.store(false, std::memory_order_relaxed);
        if (!isSwordLoadedNow)
            g_isSwordDyn.loggedReady.store(false, std::memory_order_relaxed);
        if (!sickleLoadedNow)
            g_sickleChainDyn.loggedReady.store(false, std::memory_order_relaxed);
        if (!sulSwordLoadedNow)
            g_sulSwordDyn.loggedReady.store(false, std::memory_order_relaxed);
        if (!helmHammerLoadedNow)
            g_helmHammerDyn.loggedReady.store(false, std::memory_order_relaxed);
        if (!sauronMaceLoadedNow)
            g_sauronMaceDyn.loggedReady.store(false, std::memory_order_relaxed);
        if (!whipLoadedNow && !g_whipDyn.loader)
            g_whipDyn.started.store(false, std::memory_order_release);
        if (!maceLoadedNow && !g_wkMaceDyn.loader)
            g_wkMaceDyn.started.store(false, std::memory_order_release);
        if (!isSwordLoadedNow && !g_isSwordDyn.loader)
            g_isSwordDyn.started.store(false, std::memory_order_release);
        if (!sickleLoadedNow && !g_sickleChainDyn.loader)
            g_sickleChainDyn.started.store(false, std::memory_order_release);
        if (!sulSwordLoadedNow && !g_sulSwordDyn.loader)
            g_sulSwordDyn.started.store(false, std::memory_order_release);
        if (!helmHammerLoadedNow && !g_helmHammerDyn.loader)
            g_helmHammerDyn.started.store(false, std::memory_order_release);
        if (!sauronMaceLoadedNow && !g_sauronMaceDyn.loader)
            g_sauronMaceDyn.started.store(false, std::memory_order_release);
        g_weaponsPreloadDone.store(whipLoadedNow && maceLoadedNow && isSwordLoadedNow && sickleLoadedNow && sulSwordLoadedNow && helmHammerLoadedNow && sauronMaceLoadedNow, std::memory_order_release);

        g_mapTransitionUntilTick.store(GetTickCount64() + 14000ULL, std::memory_order_release);
        g_forceImmediateSiegeScan.store(true, std::memory_order_release);

        CF_LOG_VERBOSE(
            "Captain Forms: BundleMgr(%s) 0x%llx -> 0x%llx (wkLoaded=%d isLoaded=%d sisLoaded=%d bgLoaded=%d whipRAM=%d maceRAM=%d isSwordRAM=%d sickleRAM=%d)",
            tag ? tag : "?",
            static_cast<unsigned long long>(prevMgr),
            static_cast<unsigned long long>(mgrAddr),
            wkLoadedNow ? 1 : 0,
            isLoadedNow ? 1 : 0,
            sisLoadedNow ? 1 : 0,
            bgLoadedNow ? 1 : 0,
            whipLoadedNow ? 1 : 0,
            maceLoadedNow ? 1 : 0,
            isSwordLoadedNow ? 1 : 0,
            sickleLoadedNow ? 1 : 0);
    }

    bool __fastcall Hooked_SpawnGateInner(void* spawnerCtx, void* remappedArchRec, void* spawner160)
    {
        const bool ok = g_origSpawnGateInner ? g_origSpawnGateInner(spawnerCtx, remappedArchRec, spawner160) : false;
        if (ok)
            return true;

        if (g_runtimeHooksReady.load(std::memory_order_relaxed) &&
            g_preSpawnDiagLogs.load(std::memory_order_relaxed) < 24)
        {
            Address bundleAddr = 0;
            auto fnGetModel = ResolveFn<void*(__fastcall*)(void*)>(Rva::GetCharacterModel);
            auto fnGetBundle = ResolveFn<void*(__fastcall*)(void*)>(Rva::GetCharacterBundle);
            if (remappedArchRec && fnGetModel && fnGetBundle)
            {
                if (void* model = fnGetModel(remappedArchRec))
                    bundleAddr = reinterpret_cast<Address>(fnGetBundle(model));
            }
            const bool isBoss = IsBossBundleFast(bundleAddr);
            const bool inSiege = g_cachedSiegeActive.load(std::memory_order_relaxed);
            if ((isBoss || inSiege) &&
                ShouldEmitPreSpawnDiag(reinterpret_cast<Address>(remappedArchRec), 0x1666F0u, 3500ULL))
            {
                char name[96]{};
                std::uint8_t curSpawned = 0, maxSpawn = 0, flags4 = 0;
                TryReadSpawnerGateInfoSafe(spawnerCtx, name, sizeof(name), curSpawned, maxSpawn, flags4);
                CF_LOG_VERBOSE(
                    "Captain Forms: PreSpawn[GateInner 0x1666F0] REJECT spawner=%s(%u/%u) arch=0x%llx(%s) bundle=%s inSiege=%d",
                    name[0] ? name : "unnamed",
                    static_cast<unsigned>(curSpawned),
                    static_cast<unsigned>(maxSpawn),
                    static_cast<unsigned long long>(reinterpret_cast<Address>(remappedArchRec)),
                    ReadRecordName(reinterpret_cast<Address>(remappedArchRec)).c_str(),
                    bundleAddr ? ReadRecordName(bundleAddr).c_str() : "?",
                    inSiege ? 1 : 0);
            }
        }
        return false;
    }

    bool __fastcall Hooked_SpawnerAssaultOrJob(void* spawnerCtx, void* a2, void* logCtx)
    {
        const bool ok = g_origSpawnerAssault ? g_origSpawnerAssault(spawnerCtx, a2, logCtx) : false;
        if (ok)
            return true;

        if (g_runtimeHooksReady.load(std::memory_order_relaxed) &&
            g_cachedSiegeActive.load(std::memory_order_relaxed) &&
            g_preSpawnDiagLogs.load(std::memory_order_relaxed) < 24)
        {
            char name[96]{};
            std::uint8_t curSpawned = 0, maxSpawn = 0, flags4 = 0;
            if (TryReadSpawnerGateInfoSafe(spawnerCtx, name, sizeof(name), curSpawned, maxSpawn, flags4) &&
                IsSpawnerInterestingForLog(name, curSpawned, maxSpawn) &&
                ShouldEmitPreSpawnDiag(reinterpret_cast<Address>(spawnerCtx), 0x1AC1390u, 4000ULL))
            {
                Address slotFilter = 0, gm = 0, fs = 0, factionRec = 0;
                const Address base = g_gameBase.load(std::memory_order_relaxed);
                Address rawFm = 0, rawChar = 0, evt = 0;
                std::uint64_t flags508 = 0;
                auto fnResolveFm = ResolveFn<ResolveSpawnFmFn>(Rva::ResolveSpawnFM);
                if (TryReadDirectSafe(reinterpret_cast<Address>(spawnerCtx) + 0x1C0, slotFilter) &&
                    base && fnResolveFm &&
                    TryReadDirectSafe(base + Rva::GlobalGameManagerPtr, gm) && FastPtrOk(reinterpret_cast<const void*>(gm)) &&
                    TryReadDirectSafe(gm + 0x6C68, fs) && FastPtrOk(reinterpret_cast<const void*>(fs)) &&
                    TryReadDirectSafe(fs + 0x1B8, factionRec) && FastPtrOk(reinterpret_cast<const void*>(factionRec)))
                {
                    rawFm = reinterpret_cast<Address>(fnResolveFm(
                        reinterpret_cast<void*>(fs),
                        reinterpret_cast<void*>(factionRec),
                        reinterpret_cast<void*>(slotFilter)));
                    if (FastPtrOk(reinterpret_cast<const void*>(rawFm)) && ((rawFm & 7u) == 0u))
                    {
                        TryReadDirectSafe(rawFm + FmOffset::CharacterRecord, rawChar);
                        TryReadDirectSafe(rawFm + FmOffset::Flags, flags508);
                        TryReadDirectSafe(rawFm + FmOffset::FactionEvent, evt);
                    }
                }
                CF_LOG_VERBOSE(
                    "Captain Forms: PreSpawn[SpawnerAssault 0x1AC1390] REJECT spawner=%s(%u/%u) slotFilter=%s rawFm=0x%llx(%s) flags=0x%llx(b1=%d,b2=%d) evt=0x%llx",
                    name[0] ? name : "unnamed",
                    static_cast<unsigned>(curSpawned),
                    static_cast<unsigned>(maxSpawn),
                    slotFilter ? ReadRecordName(slotFilter).c_str() : "null",
                    static_cast<unsigned long long>(rawFm),
                    rawChar ? ReadRecordName(rawChar).c_str() : "null",
                    static_cast<unsigned long long>(flags508),
                    ((flags508 & 0x02ULL) != 0) ? 1 : 0,
                    ((flags508 & 0x04ULL) != 0) ? 1 : 0,
                    static_cast<unsigned long long>(evt));
            }
        }
        return false;
    }

    bool __fastcall Hooked_IsBundleLoaded(void* bundleMgr, void* bundleRec)
    {
        if (!g_origIsBundleLoaded)
            return false;

        bool loaded = g_origIsBundleLoaded(bundleMgr, bundleRec);
        const bool preloadDone = g_bundlePreloadDone.load(std::memory_order_relaxed);
        if (loaded && preloadDone)
            return true;

        const Address bAddr = reinterpret_cast<Address>(bundleRec);

        const bool isBossUnloaded = (!loaded && IsBossBundleFast(bAddr));
        if (!isBossUnloaded && preloadDone)
            return loaded;

        if (t_inBundleRequest || !bundleMgr || !g_runtimeHooksReady.load(std::memory_order_relaxed))
            return loaded;

        if (bundleMgr != GetLiveBundleMgr())
            return loaded;

        const Address mgrAddr = reinterpret_cast<Address>(bundleMgr);
        if (g_cachedBundleMgr.load(std::memory_order_relaxed) != mgrAddr)
        {
            ResetMapTransitionState(mgrAddr, "IsBundleLoaded");

            // Kick off immediate character bundle preload on map/Conquest BundleMgr transition
            if (g_tgRecords.bundleWitchKing &&
                !g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(g_tgRecords.bundleWitchKing)))
            {
                RequestBundleIfNeeded(bundleMgr, g_tgRecords.bundleWitchKing, 0, "MapLoadWK");
            }
            if (g_tgRecords.bundleIsildur &&
                !g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(g_tgRecords.bundleIsildur)))
            {
                RequestBundleIfNeeded(bundleMgr, g_tgRecords.bundleIsildur, 0, "MapLoadIS");
            }
            if (g_tgRecords.bundleSisters &&
                !g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(g_tgRecords.bundleSisters)))
            {
                RequestBundleIfNeeded(bundleMgr, g_tgRecords.bundleSisters, 0, "MapLoadSIS");
            }
            if (g_tgRecords.bundleSuladan &&
                !g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(g_tgRecords.bundleSuladan)))
            {
                RequestBundleIfNeeded(bundleMgr, g_tgRecords.bundleSuladan, 0, "MapLoadSUL");
            }
            if (g_tgRecords.bundleHelm &&
                !g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(g_tgRecords.bundleHelm)))
            {
                RequestBundleIfNeeded(bundleMgr, g_tgRecords.bundleHelm, 0, "MapLoadHM");
            }
            if (g_tgRecords.bundleSauronWar &&
                !g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(g_tgRecords.bundleSauronWar)))
            {
                RequestBundleIfNeeded(bundleMgr, g_tgRecords.bundleSauronWar, 0, "MapLoadSRNWF");
            }
            if (g_tgRecords.bundleAnnatar &&
                !g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(g_tgRecords.bundleAnnatar)))
            {
                RequestBundleIfNeeded(bundleMgr, g_tgRecords.bundleAnnatar, 0, "MapLoadANN");
            }
            if (g_tgRecords.bundleBaranor &&
                !g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(g_tgRecords.bundleBaranor)))
            {
                RequestBundleIfNeeded(bundleMgr, g_tgRecords.bundleBaranor, 0, "MapLoadBAR");
            }
            if (g_tgRecords.bundleIdril &&
                !g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(g_tgRecords.bundleIdril)))
            {
                RequestBundleIfNeeded(bundleMgr, g_tgRecords.bundleIdril, 0, "MapLoadIDR");
            }
            if (g_tgRecords.bundleCastamir &&
                !g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(g_tgRecords.bundleCastamir)))
            {
                RequestBundleIfNeeded(bundleMgr, g_tgRecords.bundleCastamir, 0, "MapLoadCAS");
            }
            if (g_tgRecords.bundleBalrog &&
                !g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(g_tgRecords.bundleBalrog)))
            {
                RequestBundleIfNeeded(bundleMgr, g_tgRecords.bundleBalrog, 0, "MapLoadBG");
            }
        }

        if (isBossUnloaded)
        {
            if (bAddr == g_tgRecords.bundleBalrog)
                g_balrogBundleReady.store(false, std::memory_order_relaxed);
            if (bAddr == g_tgRecords.bundleWitchKing)
                g_wkBundleReady.store(false, std::memory_order_relaxed);
            if (bAddr == g_tgRecords.bundleIsildur)
                g_isildurBundleReady.store(false, std::memory_order_relaxed);
            if (bAddr == g_tgRecords.bundleSisters)
                g_sistersBundleReady.store(false, std::memory_order_relaxed);
            if (bAddr == g_tgRecords.bundleSuladan)
                g_suladanBundleReady.store(false, std::memory_order_relaxed);
            if (bAddr == g_tgRecords.bundleHelm)
                g_helmBundleReady.store(false, std::memory_order_relaxed);
            if (bAddr == g_tgRecords.bundleSauronWar)
                g_sauronWarBundleReady.store(false, std::memory_order_relaxed);
            if (bAddr == g_tgRecords.bundleAnnatar)
                g_annatarBundleReady.store(false, std::memory_order_relaxed);
            if (bAddr == g_tgRecords.bundleBaranor)
                g_baranorBundleReady.store(false, std::memory_order_relaxed);
            if (bAddr == g_tgRecords.bundleIdril)
                g_idrilBundleReady.store(false, std::memory_order_relaxed);
            if (bAddr == g_tgRecords.bundleCastamir)
                g_castamirBundleReady.store(false, std::memory_order_relaxed);
            g_bundlePreloadDone.store(false, std::memory_order_relaxed);
            RequestBundleIfNeeded(bundleMgr, bAddr, 250, "IsBundleLoaded");
            loaded = g_origIsBundleLoaded(bundleMgr, bundleRec);
        }
        else if (!preloadDone)
        {
            const ULONGLONG now = GetTickCount64();
            ULONGLONG prev = g_lastPreloadPollTick.load(std::memory_order_relaxed);
            const int curAttempts = g_preloadAttempts.load(std::memory_order_relaxed);
            const ULONGLONG pollIntervalMs = (curAttempts < 16) ? 350ULL : 2000ULL;
            if (now - prev >= pollIntervalMs && g_lastPreloadPollTick.compare_exchange_strong(prev, now))
            {
                if (g_tgRecords.bundleBalrog && !g_balrogBundleReady.load(std::memory_order_relaxed))
                {
                    if (g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(g_tgRecords.bundleBalrog)))
                        g_balrogBundleReady.store(true, std::memory_order_relaxed);
                    else
                        RequestBundleIfNeeded(bundleMgr, g_tgRecords.bundleBalrog, pollIntervalMs, "PreloadBalrogTick");
                }
                if (g_tgRecords.bundleWitchKing && !g_wkBundleReady.load(std::memory_order_relaxed))
                {
                    if (g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(g_tgRecords.bundleWitchKing)))
                        g_wkBundleReady.store(true, std::memory_order_relaxed);
                    else
                        RequestBundleIfNeeded(bundleMgr, g_tgRecords.bundleWitchKing, pollIntervalMs, "PreloadWitchKingTick");
                }
                if (g_tgRecords.bundleIsildur && !g_isildurBundleReady.load(std::memory_order_relaxed))
                {
                    if (g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(g_tgRecords.bundleIsildur)))
                        g_isildurBundleReady.store(true, std::memory_order_relaxed);
                    else
                        RequestBundleIfNeeded(bundleMgr, g_tgRecords.bundleIsildur, pollIntervalMs, "PreloadIsildurTick");
                }
                if (g_tgRecords.bundleSisters && !g_sistersBundleReady.load(std::memory_order_relaxed))
                {
                    if (g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(g_tgRecords.bundleSisters)))
                        g_sistersBundleReady.store(true, std::memory_order_relaxed);
                    else
                        RequestBundleIfNeeded(bundleMgr, g_tgRecords.bundleSisters, pollIntervalMs, "PreloadSistersTick");
                }
                if (g_tgRecords.bundleSuladan && !g_suladanBundleReady.load(std::memory_order_relaxed))
                {
                    if (g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(g_tgRecords.bundleSuladan)))
                        g_suladanBundleReady.store(true, std::memory_order_relaxed);
                    else
                        RequestBundleIfNeeded(bundleMgr, g_tgRecords.bundleSuladan, pollIntervalMs, "PreloadSuladanTick");
                }
                if (g_tgRecords.bundleHelm && !g_helmBundleReady.load(std::memory_order_relaxed))
                {
                    if (g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(g_tgRecords.bundleHelm)))
                        g_helmBundleReady.store(true, std::memory_order_relaxed);
                    else
                        RequestBundleIfNeeded(bundleMgr, g_tgRecords.bundleHelm, pollIntervalMs, "PreloadHelmTick");
                }
                if (g_tgRecords.bundleSauronWar && !g_sauronWarBundleReady.load(std::memory_order_relaxed))
                {
                    if (g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(g_tgRecords.bundleSauronWar)))
                        g_sauronWarBundleReady.store(true, std::memory_order_relaxed);
                    else
                        RequestBundleIfNeeded(bundleMgr, g_tgRecords.bundleSauronWar, pollIntervalMs, "PreloadSauronWarTick");
                }
                if (g_tgRecords.bundleAnnatar && !g_annatarBundleReady.load(std::memory_order_relaxed))
                {
                    if (g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(g_tgRecords.bundleAnnatar)))
                        g_annatarBundleReady.store(true, std::memory_order_relaxed);
                    else
                        RequestBundleIfNeeded(bundleMgr, g_tgRecords.bundleAnnatar, pollIntervalMs, "PreloadAnnatarTick");
                }
                if (g_tgRecords.bundleBaranor && !g_baranorBundleReady.load(std::memory_order_relaxed))
                {
                    if (g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(g_tgRecords.bundleBaranor)))
                        g_baranorBundleReady.store(true, std::memory_order_relaxed);
                    else
                        RequestBundleIfNeeded(bundleMgr, g_tgRecords.bundleBaranor, pollIntervalMs, "PreloadBaranorTick");
                }
                if (g_tgRecords.bundleIdril && !g_idrilBundleReady.load(std::memory_order_relaxed))
                {
                    if (g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(g_tgRecords.bundleIdril)))
                        g_idrilBundleReady.store(true, std::memory_order_relaxed);
                    else
                        RequestBundleIfNeeded(bundleMgr, g_tgRecords.bundleIdril, pollIntervalMs, "PreloadIdrilTick");
                }
                if (g_tgRecords.bundleCastamir && !g_castamirBundleReady.load(std::memory_order_relaxed))
                {
                    if (g_origIsBundleLoaded(bundleMgr, reinterpret_cast<void*>(g_tgRecords.bundleCastamir)))
                        g_castamirBundleReady.store(true, std::memory_order_relaxed);
                    else
                        RequestBundleIfNeeded(bundleMgr, g_tgRecords.bundleCastamir, pollIntervalMs, "PreloadCastamirTick");
                }

                const int attempts = g_preloadAttempts.fetch_add(1, std::memory_order_relaxed) + 1;
                const bool balrogDone = (!g_tgRecords.bundleBalrog || g_balrogBundleReady.load(std::memory_order_relaxed));
                const bool wkDone = (!g_tgRecords.bundleWitchKing || g_wkBundleReady.load(std::memory_order_relaxed));
                const bool isDone = (!g_tgRecords.bundleIsildur || g_isildurBundleReady.load(std::memory_order_relaxed));
                const bool sisDone = (!g_tgRecords.bundleSisters || g_sistersBundleReady.load(std::memory_order_relaxed));
                const bool sulDone = (!g_tgRecords.bundleSuladan || g_suladanBundleReady.load(std::memory_order_relaxed));
                const bool helmDone = (!g_tgRecords.bundleHelm || g_helmBundleReady.load(std::memory_order_relaxed));
                const bool srnDone = (!g_tgRecords.bundleSauronWar || g_sauronWarBundleReady.load(std::memory_order_relaxed));
                const bool annDone = (!g_tgRecords.bundleAnnatar || g_annatarBundleReady.load(std::memory_order_relaxed));
                const bool barDone = (!g_tgRecords.bundleBaranor || g_baranorBundleReady.load(std::memory_order_relaxed));
                const bool idrDone = (!g_tgRecords.bundleIdril || g_idrilBundleReady.load(std::memory_order_relaxed));
                const bool casDone = (!g_tgRecords.bundleCastamir || g_castamirBundleReady.load(std::memory_order_relaxed));
                if (balrogDone && wkDone && isDone && sisDone && sulDone && helmDone && srnDone && annDone && barDone && idrDone && casDone)
                {
                    g_bundlePreloadDone.store(true, std::memory_order_relaxed);
                    CF_LOG_VERBOSE(
                        "Captain Forms: Preload bundles concluido (balrog=%d, wk=%d, isildur=%d, sisters=%d, suladan=%d, helm=%d, sauronWF=%d, annatar=%d, baranor=%d, idril=%d, castamir=%d, attempts=%d).",
                        balrogDone ? 1 : 0, wkDone ? 1 : 0, isDone ? 1 : 0, sisDone ? 1 : 0, sulDone ? 1 : 0, helmDone ? 1 : 0, srnDone ? 1 : 0, annDone ? 1 : 0, barDone ? 1 : 0, idrDone ? 1 : 0, casDone ? 1 : 0, attempts);
                }
            }
        }
        return loaded;
    }

    bool __fastcall Hooked_SpawnGate(void* spawnerCtx, void* archetypeRec, void* logCtx)
    {
        bool allowed = g_origSpawnGate ? g_origSpawnGate(spawnerCtx, archetypeRec, logCtx) : false;
        if (allowed)
            return true;

        if (archetypeRec && g_runtimeHooksReady.load(std::memory_order_relaxed))
        {
            Address bundleAddr = 0;
            auto fnGetModel = ResolveFn<void*(__fastcall*)(void*)>(Rva::GetCharacterModel);
            auto fnGetBundle = ResolveFn<void*(__fastcall*)(void*)>(Rva::GetCharacterBundle);
            if (fnGetModel && fnGetBundle)
            {
                if (void* model = fnGetModel(archetypeRec))
                    bundleAddr = reinterpret_cast<Address>(fnGetBundle(model));
            }
            const bool isBoss = IsBossBundleFast(bundleAddr);
            const bool inSiege = g_cachedSiegeActive.load(std::memory_order_relaxed);
            if (isBoss)
            {
                if (void* mgr = GetLiveBundleMgr())
                {
                    RequestBundleIfNeeded(mgr, bundleAddr, 50, "SpawnGate");
                    if (!g_weaponsPreloadDone.load(std::memory_order_relaxed))
                        EnsureAllBossWeaponDynamicBundles("SpawnGate", 50);
                    allowed = g_origSpawnGate ? g_origSpawnGate(spawnerCtx, archetypeRec, logCtx) : false;
                }
            }
            if (!allowed && (isBoss || inSiege) &&
                g_preSpawnDiagLogs.load(std::memory_order_relaxed) < 24 &&
                ShouldEmitPreSpawnDiag(reinterpret_cast<Address>(spawnerCtx), reinterpret_cast<Address>(archetypeRec), 3000ULL))
            {
                void* mgr = GetLiveBundleMgr();
                const bool bundleLoadedNow = (mgr && bundleAddr && g_origIsBundleLoaded)
                    ? g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(bundleAddr))
                    : false;
                char name[96]{};
                std::uint8_t curSpawned = 0, maxSpawn = 0, flags4 = 0;
                TryReadSpawnerGateInfoSafe(spawnerCtx, name, sizeof(name), curSpawned, maxSpawn, flags4);
                CF_LOG_VERBOSE(
                    "Captain Forms: PreSpawn[SpawnGate 0x16652C] REJECT spawner=%s(%u/%u) arch=%s bundle=%s(loaded=%d) inSiege=%d",
                    name[0] ? name : "unnamed",
                    static_cast<unsigned>(curSpawned),
                    static_cast<unsigned>(maxSpawn),
                    ReadRecordName(reinterpret_cast<Address>(archetypeRec)).c_str(),
                    bundleAddr ? ReadRecordName(bundleAddr).c_str() : "?",
                    bundleLoadedNow ? 1 : 0,
                    inSiege ? 1 : 0);
            }
        }
        return allowed;
    }

    Address FindActiveBossBodyguardFm(Address preferredCharRec = 0)
    {
        const Address base = g_gameBase.load();
        if (!base)
            return 0;

        auto fnGetCtx = ResolveFn<void*(__fastcall*)(void*, void*)>(Rva::GetArmyContext);
        auto fnGetFlagBit = ResolveFn<bool(__fastcall*)(void*, std::uint32_t)>(Rva::GetFlagBit);
        auto fnGetBgSlot = ResolveFn<std::int32_t(__fastcall*)(void*)>(Rva::GetBodyguardSlot);
        if (!fnGetCtx || !fnGetFlagBit)
            return 0;

        Address gm = 0, fs = 0, factionRec = 0;
        if (!Read(base + Rva::GlobalGameManagerPtr, gm) || !gm)
            return 0;
        if (!Read(gm + 0x6C68, fs) || !fs)
            return 0;
        if (!Read(fs + 0x1B8, factionRec) || !factionRec)
            return 0;

        void* ctx = fnGetCtx(reinterpret_cast<void*>(fs + 0x98), reinterpret_cast<void*>(factionRec));
        if (!ctx)
            return 0;

        Address begin = 0, end = 0;
        if (!Read(reinterpret_cast<Address>(ctx) + 0x18, begin) ||
            !Read(reinterpret_cast<Address>(ctx) + 0x20, end) ||
            !begin || end <= begin)
        {
            return 0;
        }

        const std::size_t count = (end - begin) / sizeof(Address);
        if (count > 512)
            return 0;

        Address preferredSlotFm = 0;
        Address anySlotFm = 0;
        Address preferredBackupFm = 0;
        Address backupFm = 0;
        for (std::size_t i = 0; i < count; ++i)
        {
            Address fm = 0;
            if (!Read(begin + i * sizeof(Address), fm) || !fm || !IsReadable(fm, 0x528))
                continue;

            Address charRec = 0, spawned = 0;
            if (!Read(fm + FmOffset::CharacterRecord, charRec) ||
                !ContainsPtr(g_tgRecords.whitelistedBossModels, charRec))
            {
                continue;
            }
            if (!Read(fm + FmOffset::SpawnedChar, spawned) || spawned != 0)
                continue;
            if (fnGetFlagBit(reinterpret_cast<void*>(fm), 2))
                continue;

            const bool isPreferred = (preferredCharRec && charRec == preferredCharRec);
            const bool bit29 = fnGetFlagBit(reinterpret_cast<void*>(fm), 29);
            const std::int32_t slot = fnGetBgSlot ? fnGetBgSlot(reinterpret_cast<void*>(fm)) : -1;
            if (slot >= 0)
            {
                if (isPreferred)
                    preferredSlotFm = fm;
                else if (!anySlotFm)
                    anySlotFm = fm;
            }
            else if (bit29)
            {
                if (isPreferred && !preferredBackupFm)
                    preferredBackupFm = fm;
                else if (!backupFm)
                    backupFm = fm;
            }
        }
        if (preferredSlotFm)
            return preferredSlotFm;
        if (anySlotFm)
            return anySlotFm;
        return preferredBackupFm ? preferredBackupFm : backupFm;
    }

    void* __fastcall Hooked_QueueFmSpawn(
        void* queue,
        void* fm,
        void* posRot,
        void* nameStr,
        void* opt,
        std::uint32_t hash,
        std::uint8_t superJump)
    {
        ++t_queueFmSpawnCount;
        if (FastPtrOk(fm) && g_runtimeHooksReady.load(std::memory_order_relaxed))
        {
            const Address fmAddr = reinterpret_cast<Address>(fm);
            const Address charRec = *reinterpret_cast<const Address*>(fmAddr + FmOffset::CharacterRecord);
            if (IsBossModelFast(charRec) && IsReadable(fmAddr, 0x528))
            {
                superJump = 0;
                CF_LOG_VERBOSE(
                    "Captain Forms: QueueFmSpawn boss fm=0x%llx (%s), superJump=0",
                    static_cast<unsigned long long>(fmAddr),
                    ReadRecordName(charRec).c_str());
            }
        }
        return g_origQueueFmSpawn
            ? g_origQueueFmSpawn(queue, fm, posRot, nameStr, opt, hash, superJump)
            : nullptr;
    }

    bool __fastcall Hooked_SummonAction(void* action, void* a2, void* a3)
    {
        g_saCallCount.fetch_add(1u, std::memory_order_relaxed);
        if (g_autoTeleportTickDue.load(std::memory_order_relaxed))
            Mod::RunMainThreadPeriodicTasks(0, "SA");

        if (!g_weaponsPreloadDone.load(std::memory_order_relaxed) &&
            g_runtimeHooksReady.load(std::memory_order_acquire))
        {
            // Trigger EquippedItemBundleLoader::ctor once strictly from main gameplay thread
            EnsureAllBossWeaponDynamicBundles("MainTick", 1500);
        }

        const int prevQueues = t_queueFmSpawnCount;
        bool ok = g_origSummonAction ? g_origSummonAction(action, a2, a3) : false;
        const int newQueues = t_queueFmSpawnCount - prevQueues;

        if ((ok && newQueues > 0) || !FastPtrOk(action) || !g_runtimeHooksReady.load(std::memory_order_relaxed))
        {
            if (newQueues > 0 && g_summonDiagLogs.fetch_add(1, std::memory_order_relaxed) < 16)
            {
                CF_LOG_VERBOSE(
                    "Captain Forms: [SUMMON-DIAG] action=0x%llx ok=%d newQueues=%d (native-queued)",
                    static_cast<unsigned long long>(reinterpret_cast<Address>(action)),
                    ok ? 1 : 0,
                    newQueues);
            }
            return ok;
        }

        const Address arg40 = *reinterpret_cast<const Address*>(reinterpret_cast<Address>(action) + 0x40);
        if (!FastPtrOk(reinterpret_cast<const void*>(arg40)))
            return ok;

        const std::size_t cacheIdx = (arg40 >> 5) & 63;
        if (g_nonBgActionCache[cacheIdx].load(std::memory_order_relaxed) == arg40)
            return ok;

        bool isBgSummon = false;
        Address summonRecAddr = 0;
        Address bgFieldAddr = 0;
        auto fnGetNpcSummon = ResolveFn<void*(__fastcall*)(void*)>(Rva::GetActionNpcSummon);
        auto fnGetBgField = ResolveFn<void*(__fastcall*)(void*)>(Rva::IsBodyguardNpcSummon);
        if (fnGetNpcSummon && fnGetBgField)
        {
            if (void* summonRec = fnGetNpcSummon(reinterpret_cast<void*>(arg40)))
            {
                summonRecAddr = reinterpret_cast<Address>(summonRec);
                bgFieldAddr = reinterpret_cast<Address>(fnGetBgField(summonRec));
                isBgSummon = (bgFieldAddr != 0);
            }
        }

        if (!isBgSummon)
        {
            if (summonRecAddr != 0 && g_summonDiagLogs.fetch_add(1, std::memory_order_relaxed) < 16)
            {
                CF_LOG_VERBOSE(
                    "Captain Forms: [SUMMON-DIAG] non-bg arg40=0x%llx(%s) rec=0x%llx ok=%d newQueues=%d",
                    static_cast<unsigned long long>(arg40),
                    ReadRecordName(arg40).c_str(),
                    static_cast<unsigned long long>(summonRecAddr),
                    ok ? 1 : 0,
                    newQueues);
            }
            g_nonBgActionCache[cacheIdx].store(arg40, std::memory_order_relaxed);
            return ok;
        }

        CF_LOG_VERBOSE(
            "Captain Forms: SummonAction arg40=0x%llx (%s) rec=0x%llx bgPtr=0x%llx isBg=1 ok=%d newQueues=%d",
            static_cast<unsigned long long>(arg40),
            ReadRecordName(arg40).c_str(),
            static_cast<unsigned long long>(summonRecAddr),
            static_cast<unsigned long long>(bgFieldAddr),
            ok ? 1 : 0,
            newQueues);

        if ((!ok || newQueues == 0) && g_origQueueFmSpawn)
        {
            const Address preferredChar = (g_selectedBossPreset == 10)
                ? g_tgRecords.charCastamir
                : ((g_selectedBossPreset == 9)
                ? g_tgRecords.charIdril
                : ((g_selectedBossPreset == 8)
                ? g_tgRecords.charBaranor
                : ((g_selectedBossPreset == 7)
                    ? g_tgRecords.charAnnatar
                : ((g_selectedBossPreset == 6)
                    ? g_tgRecords.charSauronWar
                    : ((g_selectedBossPreset == 5)
                        ? g_tgRecords.charHelm
                        : ((g_selectedBossPreset == 4)
                            ? g_tgRecords.charSuladan
                            : ((g_selectedBossPreset == 3)
                                ? g_tgRecords.charTwin1
                                : ((g_selectedBossPreset == 2)
                                    ? g_tgRecords.charIsildur
                                    : ((g_selectedBossPreset == 1) ? g_tgRecords.charWitchKing : g_tgRecords.charBalrog)))))))));
            const Address bossFm = FindActiveBossBodyguardFm(preferredChar);
            if (bossFm)
            {
                const Address base = g_gameBase.load();
                Address charRec = 0;
                Read(bossFm + FmOffset::CharacterRecord, charRec);

                auto fnGetBundle = ResolveFn<void*(__fastcall*)(void*)>(Rva::GetCharacterBundle);
                void* mgr = GetLiveBundleMgr();
                Address bundleAddr = (fnGetBundle && charRec)
                    ? reinterpret_cast<Address>(fnGetBundle(reinterpret_cast<void*>(charRec)))
                    : 0;
                if (mgr && bundleAddr)
                    RequestBundleIfNeeded(mgr, bundleAddr, 50, "SummonFallback");
                EnsureAllBossWeaponDynamicBundles("SummonFallback", 50);

                Address playerBegin = 0, playerEnd = 0, playerEntity = 0;
                if (base && Read(base + Rva::GlobalPlayerEntityBegin, playerBegin) &&
                    Read(base + Rva::GlobalPlayerEntityEnd, playerEnd) &&
                    playerBegin && playerBegin < playerEnd)
                {
                    Read(playerBegin, playerEntity);
                }

                Address clientShell = 0, subMgr = 0, spawnQueue = 0;
                if (base && Read(base + Rva::GlobalGameClientShell, clientShell) && clientShell &&
                    Read(clientShell + 0x778, subMgr) && subMgr)
                {
                    Read(subMgr + 0x30, spawnQueue);
                }

                auto fnPosCopy = ResolveFn<float*(__fastcall*)(void*, float*)>(Rva::PositionCopyFromObject);
                if (playerEntity && spawnQueue && fnPosCopy)
                {
                    float posRot[16]{};
                    fnPosCopy(reinterpret_cast<void*>(playerEntity), posRot);
                    char emptyStr[32]{};
                    void* req = g_origQueueFmSpawn(
                        reinterpret_cast<void*>(spawnQueue),
                        reinterpret_cast<void*>(bossFm),
                        posRot,
                        emptyStr,
                        nullptr,
                        0,
                        0);
                    CF_LOG_VERBOSE(
                        "Captain Forms: FALLBACK QueueFmSpawn boss fm=0x%llx (%s) pos=(%.1f,%.1f,%.1f) req=0x%llx",
                        static_cast<unsigned long long>(bossFm),
                        ReadRecordName(charRec).c_str(),
                        posRot[0], posRot[1], posRot[2],
                        static_cast<unsigned long long>(reinterpret_cast<Address>(req)));
                    if (req)
                        ok = true;
                }
                else
                {
                    CF_LOG_VERBOSE(
                        "Captain Forms: FALLBACK abortado player=0x%llx queue=0x%llx",
                        static_cast<unsigned long long>(playerEntity),
                        static_cast<unsigned long long>(spawnQueue));
                }
            }
        }
        return ok;
    }

    bool IsResidualBossSmcSlot(std::uint32_t slot)
    {
        return slot == 6 || (slot >= 8 && slot < 23);
    }

    bool HasResidualBossSmcSlots(Address fm)
    {
        Address smc = 0;
        if (!fm || !IsReadable(fm + FmOffset::SMCStorage, sizeof(Address)) ||
            !Read(fm + FmOffset::SMCStorage, smc) || !smc ||
            !IsReadable(smc + 0x28, 23 * sizeof(Address)))
        {
            return false;
        }
        for (std::uint32_t slot = 0; slot < 23; ++slot)
        {
            if (!IsResidualBossSmcSlot(slot))
                continue;
            Address val = 0;
            if (Read(smc + 0x28 + static_cast<Address>(slot) * sizeof(Address), val) && val != 0)
                return true;
        }
        return false;
    }

    int ClearResidualBossSmcSlots(Address fm, const char* tag)
    {
        Address smc = 0;
        if (!fm || !IsReadable(fm + FmOffset::SMCStorage, sizeof(Address)) ||
            !Read(fm + FmOffset::SMCStorage, smc) || !smc ||
            !IsReadable(smc + 0x28, 23 * sizeof(Address)))
        {
            return 0;
        }
        auto fnSetSmcSlot = ResolveFn<bool(__fastcall*)(void*, std::uint32_t, void*, void*, void*)>(Rva::SetSMCSlot);
        if (!fnSetSmcSlot)
            return 0;

        int cleared = 0;
        for (std::uint32_t slot = 0; slot < 23; ++slot)
        {
            if (!IsResidualBossSmcSlot(slot))
                continue;
            Address val = 0;
            if (Read(smc + 0x28 + static_cast<Address>(slot) * sizeof(Address), val) && val != 0)
            {
                fnSetSmcSlot(reinterpret_cast<void*>(smc), slot, nullptr, nullptr, nullptr);
                ++cleared;
            }
        }
        if (cleared > 0)
        {
            CF_LOG_VERBOSE(
                "Captain Forms: SMCStorage[%s] fm=0x%llx limpou %d slots residuais de armadura Orc (6,8..22)",
                tag,
                static_cast<unsigned long long>(fm),
                cleared);
        }
        return cleared;
    }

    void AutoRepairBossFmForSpawn(Address fm, const char* sourceTag)
    {
        if (t_inAutoRepair || !fm || !IsReadable(fm, 0x528))
            return;

        Address charRec = 0, roleRec = 0, persRec = 0, tribeRec = 0;
        Read(fm + FmOffset::CharacterRecord, charRec);
        Read(fm + FmOffset::RoleRecord, roleRec);
        Read(fm + FmOffset::PersonalityRecord, persRec);
        Read(fm + FmOffset::TribeRecord, tribeRec);

        const bool isWk = (g_tgRecords.charWitchKing && charRec == g_tgRecords.charWitchKing);
        const bool isIs = (g_tgRecords.charIsildur && charRec == g_tgRecords.charIsildur);
        const bool isSis = ((g_tgRecords.charTwin1 && charRec == g_tgRecords.charTwin1) ||
                            (g_tgRecords.charTwin2 && charRec == g_tgRecords.charTwin2));
        const bool isSul = (g_tgRecords.charSuladan && charRec == g_tgRecords.charSuladan);
        const bool isHelm = (g_tgRecords.charHelm && charRec == g_tgRecords.charHelm);
        const bool isSauronWar = (g_tgRecords.charSauronWar && charRec == g_tgRecords.charSauronWar);
        const bool isAnnatar = (g_tgRecords.charAnnatar && charRec == g_tgRecords.charAnnatar);
        const bool isBaranor = (g_tgRecords.charBaranor && charRec == g_tgRecords.charBaranor);
        const bool isIdril = (g_tgRecords.charIdril && charRec == g_tgRecords.charIdril);
        const bool isCastamir = (g_tgRecords.charCastamir && charRec == g_tgRecords.charCastamir);
        const bool isNazgulBoss = (isWk || isIs || isSis || isSul || isHelm);
        const Address expectedPers = isCastamir
            ? (g_tgRecords.persCastamir ? g_tgRecords.persCastamir : g_tgRecords.persSilent)
            : (isIdril
            ? (g_tgRecords.persIdril ? g_tgRecords.persIdril : g_tgRecords.persSilent)
            : (isBaranor
            ? (g_tgRecords.persBaranor ? g_tgRecords.persBaranor : g_tgRecords.persSilent)
            : (isAnnatar
            ? (g_tgRecords.persAnnatar ? g_tgRecords.persAnnatar : g_tgRecords.persSilent)
            : (isSauronWar
                ? (g_tgRecords.persSauronWar ? g_tgRecords.persSauronWar : g_tgRecords.persSilent)
                : (isHelm
                    ? (g_tgRecords.persHelm ? g_tgRecords.persHelm : g_tgRecords.persSilent)
                    : (isSul
                        ? (g_tgRecords.persSuladan ? g_tgRecords.persSuladan : g_tgRecords.persSilent)
                        : (isSis
                            ? (g_tgRecords.persSisters ? g_tgRecords.persSisters : g_tgRecords.persSilent)
                            : (isIs
                                ? (g_tgRecords.persIsildur ? g_tgRecords.persIsildur : g_tgRecords.persSilent)
                                : (isWk
                                    ? (g_tgRecords.persWitchKing ? g_tgRecords.persWitchKing : g_tgRecords.persSilent)
                                    : g_tgRecords.persSilent)))))))));

        bool hasMeleeWhip = false, hasWkMace = false, hasIsSword = false, hasSickle = false, hasSulSword = false, hasHelmHammer = false, hasSauronMace = false, hasAnySlot = false;
        SummarizeFMInventory(fm, hasMeleeWhip, hasWkMace, hasAnySlot, nullptr, &hasIsSword, &hasSickle, &hasSulSword, &hasHelmHammer, &hasSauronMace);
        bool nazHasBrokenOrLegacy = false;
        const bool nazMissingExtra = isCastamir
            ? false
            : (isIdril
            ? false
            : (isBaranor
            ? false
            : (isAnnatar
            ? IsAnnatarMissingAnyItem(fm, nazHasBrokenOrLegacy)
            : (isSauronWar
                ? IsSauronWarMissingAnyItem(fm, nazHasBrokenOrLegacy)
                : (isHelm
                    ? IsHelmMissingAnyItem(fm, nazHasBrokenOrLegacy)
                    : (isSul
                        ? IsSuladanMissingAnyItem(fm, nazHasBrokenOrLegacy)
                        : (isSis
                            ? IsSistersMissingAnyItem(fm, nazHasBrokenOrLegacy)
                            : (isIs
                                ? IsIsMissingAnyItem(fm, nazHasBrokenOrLegacy)
                                : (isWk ? IsWkMissingAnyItem(fm, nazHasBrokenOrLegacy) : false)))))))));
        const bool hasWeapon = isCastamir ? HasCastamirSwordSafe(fm) : (isIdril ? HasIdrilSwordSafe(fm) : (isBaranor ? HasBaranorSwordSafe(fm) : (isAnnatar ? !nazMissingExtra : (isSauronWar ? hasSauronMace : (isHelm ? hasHelmHammer : (isSul ? hasSulSword : (isSis ? hasSickle : (isIs ? hasIsSword : (isWk ? hasWkMace : hasMeleeWhip)))))))));

        const Address expectedRole = (isSis && g_tgRecords.roleSisters)
            ? g_tgRecords.roleSisters
            : ((isCastamir && g_tgRecords.roleCastamir)
                ? g_tgRecords.roleCastamir
                : ((isIdril && g_tgRecords.roleIdril)
                ? g_tgRecords.roleIdril
                : ((isBaranor && g_tgRecords.roleBaranor)
                ? g_tgRecords.roleBaranor
                : ((isAnnatar && g_tgRecords.roleAnnatar)
                    ? g_tgRecords.roleAnnatar
                    : ((isSauronWar && g_tgRecords.roleSauronWar) ? g_tgRecords.roleSauronWar : g_tgRecords.roleEmpty)))));
        const bool wrongRole = (expectedRole && roleRec != expectedRole);
        const bool wrongPers = (expectedPers && persRec != expectedPers);
        const bool wrongTribe = (isBaranor || isIdril || isCastamir)
            ? (g_tgRecords.tribeGondor && tribeRec != g_tgRecords.tribeGondor)
            : ((isSauronWar || isAnnatar)
                ? (g_tgRecords.tribeSauron && tribeRec != g_tgRecords.tribeSauron)
                : (isNazgulBoss && g_tgRecords.tribeMystic && tribeRec != g_tgRecords.tribeMystic));
        const bool dirtySmc = (!isNazgulBoss && !isSauronWar && !isAnnatar && !isBaranor && !isIdril && !isCastamir) ? HasResidualBossSmcSlots(fm) : false;
        if (hasWeapon && !nazMissingExtra && !nazHasBrokenOrLegacy && !wrongRole && !wrongPers && !wrongTribe && !dirtySmc)
            return;

        t_inAutoRepair = true;
        auto fnSetRoleCore = ResolveFn<void(__fastcall*)(void*, void*)>(Rva::SetRoleCore);
        auto fnSetPersonality = ResolveFn<void(__fastcall*)(void*, void*)>(Rva::SetPersonality);
        auto fnRebuildDirect = ResolveFn<void(__fastcall*)(void*)>(Rva::RebuildDirect);

        if (wrongTribe)
            WriteProtected(fm + FmOffset::TribeRecord, (isBaranor || isIdril || isCastamir) ? g_tgRecords.tribeGondor : ((isSauronWar || isAnnatar) ? g_tgRecords.tribeSauron : g_tgRecords.tribeMystic));
        if (wrongRole && fnSetRoleCore)
            fnSetRoleCore(reinterpret_cast<void*>(fm), reinterpret_cast<void*>(expectedRole));
        if (wrongPers && fnSetPersonality)
            fnSetPersonality(reinterpret_cast<void*>(fm), reinterpret_cast<void*>(expectedPers));
        const bool needRebuild = (wrongRole || wrongTribe || !hasWeapon);
        if (dirtySmc || ((isNazgulBoss || isSauronWar || isAnnatar) && needRebuild && fnRebuildDirect))
            ClearResidualBossSmcSlots(fm, sourceTag);
        if (fnRebuildDirect && needRebuild)
            fnRebuildDirect(reinterpret_cast<void*>(fm));

        InspectAndEnsureBossInventory(fm, sourceTag, true);
        t_inAutoRepair = false;
    }

    void* __fastcall Hooked_SpawnCharacterFromFM(void* spawnOwner, void* aiTemplate, void* fmArg, void* posRot, void* arg5)
    {
        bool isBossSpawn = false;
        Address bossCharRec = 0;
        Address wkFm = 0;
        if (FastPtrOk(fmArg) && g_runtimeHooksReady.load(std::memory_order_relaxed))
        {
            const Address fm = reinterpret_cast<Address>(fmArg);
            const Address charRec = *reinterpret_cast<const Address*>(fm + FmOffset::CharacterRecord);
            if (IsBossModelFast(charRec) && IsReadable(fm, 0x528))
            {
                isBossSpawn = true;
                bossCharRec = charRec;
                if (IsLeashableNazgulRecord(charRec))
                {
                    wkFm = fm;
                    TrackActiveWkFm(fm);
                }
                if (void* mgr = GetLiveBundleMgr())
                {
                    auto fnGetBundle = ResolveFn<void*(__fastcall*)(void*)>(Rva::GetCharacterBundle);
                    if (fnGetBundle)
                    {
                        if (Address bAddr = reinterpret_cast<Address>(fnGetBundle(reinterpret_cast<void*>(charRec))))
                            RequestBundleIfNeeded(mgr, bAddr, 50, "SpawnCharFM");
                    }
                }
                EnsureAllBossWeaponDynamicBundles("SpawnCharFM", 50);
                AutoRepairBossFmForSpawn(fm, "SpawnCharFM");
            }
        }
        void* spawned = g_origSpawnCharacterFromFM
            ? g_origSpawnCharacterFromFM(spawnOwner, aiTemplate, fmArg, posRot, arg5)
            : nullptr;

        if (isBossSpawn)
        {
            g_forceImmediateSiegeScan.store(true, std::memory_order_release);
            if (spawned)
                RegisterSpawnedBossEntity(reinterpret_cast<Address>(spawned), reinterpret_cast<Address>(fmArg), bossCharRec);

            static std::atomic<int> s_bossSpawnLogs{ 0 };
            if (s_bossSpawnLogs.fetch_add(1, std::memory_order_relaxed) < 16)
            {
                CF_LOG_VERBOSE(
                    "Captain Forms: SpawnCharacterFromFM fm=0x%llx (%s) aiTpl=0x%llx (%s) -> ent=0x%llx",
                    static_cast<unsigned long long>(reinterpret_cast<Address>(fmArg)),
                    ReadRecordName(bossCharRec).c_str(),
                    static_cast<unsigned long long>(reinterpret_cast<Address>(aiTemplate)),
                    ReadRecordName(reinterpret_cast<Address>(aiTemplate)).c_str(),
                    static_cast<unsigned long long>(reinterpret_cast<Address>(spawned)));
            }
            if (g_tgRecords.charSauronWar && bossCharRec == g_tgRecords.charSauronWar)
            {
                CF_LOG_VERBOSE(
                    "Captain Forms: [SAURON-WF] Spawned fm=0x%llx ent=0x%llx aiTpl=0x%llx(%s) maceRAM=%d",
                    static_cast<unsigned long long>(reinterpret_cast<Address>(fmArg)),
                    static_cast<unsigned long long>(reinterpret_cast<Address>(spawned)),
                    static_cast<unsigned long long>(reinterpret_cast<Address>(aiTemplate)),
                    ReadRecordName(reinterpret_cast<Address>(aiTemplate)).c_str(),
                    IsSauronMaceDynamicLoaded() ? 1 : 0);
            }
            if (g_tgRecords.charAnnatar && bossCharRec == g_tgRecords.charAnnatar)
            {
                CF_LOG_VERBOSE(
                    "Captain Forms: [ANNATAR] Spawned fm=0x%llx ent=0x%llx aiTpl=0x%llx(%s)",
                    static_cast<unsigned long long>(reinterpret_cast<Address>(fmArg)),
                    static_cast<unsigned long long>(reinterpret_cast<Address>(spawned)),
                    static_cast<unsigned long long>(reinterpret_cast<Address>(aiTemplate)),
                    ReadRecordName(reinterpret_cast<Address>(aiTemplate)).c_str());
            }
            if (g_tgRecords.charBaranor && bossCharRec == g_tgRecords.charBaranor)
            {
                CF_LOG_VERBOSE(
                    "Captain Forms: [BARANOR] Spawned fm=0x%llx ent=0x%llx aiTpl=0x%llx(%s)",
                    static_cast<unsigned long long>(reinterpret_cast<Address>(fmArg)),
                    static_cast<unsigned long long>(reinterpret_cast<Address>(spawned)),
                    static_cast<unsigned long long>(reinterpret_cast<Address>(aiTemplate)),
                    ReadRecordName(reinterpret_cast<Address>(aiTemplate)).c_str());
            }
            if (g_tgRecords.charIdril && bossCharRec == g_tgRecords.charIdril)
            {
                CF_LOG_VERBOSE(
                    "Captain Forms: [IDRIL] Spawned fm=0x%llx ent=0x%llx aiTpl=0x%llx(%s)",
                    static_cast<unsigned long long>(reinterpret_cast<Address>(fmArg)),
                    static_cast<unsigned long long>(reinterpret_cast<Address>(spawned)),
                    static_cast<unsigned long long>(reinterpret_cast<Address>(aiTemplate)),
                    ReadRecordName(reinterpret_cast<Address>(aiTemplate)).c_str());
            }
            if (g_tgRecords.charCastamir && bossCharRec == g_tgRecords.charCastamir)
            {
                CF_LOG_VERBOSE(
                    "Captain Forms: [CASTAMIR] Spawned fm=0x%llx ent=0x%llx aiTpl=0x%llx(%s)",
                    static_cast<unsigned long long>(reinterpret_cast<Address>(fmArg)),
                    static_cast<unsigned long long>(reinterpret_cast<Address>(spawned)),
                    static_cast<unsigned long long>(reinterpret_cast<Address>(aiTemplate)),
                    ReadRecordName(reinterpret_cast<Address>(aiTemplate)).c_str());
            }
        }

        if (wkFm && spawned && IsReadable(wkFm, 0x528))
        {
            const Address inv = wkFm + FmOffset::Inventory;
            if (g_tgRecords.charWitchKing && bossCharRec == g_tgRecords.charWitchKing && g_tgRecords.itemIAmWk)
                ErasePassiveInvItem(inv, g_tgRecords.itemIAmWk);
            if (g_tgRecords.charIsildur && bossCharRec == g_tgRecords.charIsildur && g_tgRecords.itemIAmIsildur)
                ErasePassiveInvItem(inv, g_tgRecords.itemIAmIsildur);
            if (((g_tgRecords.charTwin1 && bossCharRec == g_tgRecords.charTwin1) ||
                 (g_tgRecords.charTwin2 && bossCharRec == g_tgRecords.charTwin2)) &&
                g_tgRecords.itemIAmNazgulGeneric)
                ErasePassiveInvItem(inv, g_tgRecords.itemIAmNazgulGeneric);
            if (g_tgRecords.charSuladan && bossCharRec == g_tgRecords.charSuladan && g_tgRecords.itemIAmSuladan)
                ErasePassiveInvItem(inv, g_tgRecords.itemIAmSuladan);
            if (g_tgRecords.charHelm && bossCharRec == g_tgRecords.charHelm && g_tgRecords.itemIAmHelm)
                ErasePassiveInvItem(inv, g_tgRecords.itemIAmHelm);
            if (g_tgRecords.itemBrokenEvent)
                ErasePassiveInvItem(inv, g_tgRecords.itemBrokenEvent);
            auto fnGetFlagBit = ResolveFn<bool(__fastcall*)(void*, std::uint32_t)>(Rva::GetFlagBit);
            auto fnSetFollower = ResolveFn<void(__fastcall*)(void*, bool)>(Rva::SetIsPlayerFollower);
            if (fnGetFlagBit && fnSetFollower && fnGetFlagBit(reinterpret_cast<void*>(wkFm), 27))
                fnSetFollower(reinterpret_cast<void*>(wkFm), true);
        }
        return spawned;
    }

    void* __fastcall Hooked_QueueFmSpawnExecute(void* req)
    {
        Address trackedFm = 0;
        Address trackedChar = 0;
        Address aiTemplate = 0;
        bool readyInRam = false;
        bool weaponReady = false;
        if (FastPtrOk(req) && g_runtimeHooksReady.load(std::memory_order_relaxed))
        {
            const Address reqAddr = reinterpret_cast<Address>(req);
            const Address fm = *reinterpret_cast<const Address*>(reqAddr + 0x38);
            if (FastPtrOk(reinterpret_cast<const void*>(fm)))
            {
                const Address charRec = *reinterpret_cast<const Address*>(fm + FmOffset::CharacterRecord);
                if (IsBossModelFast(charRec) && IsReadable(fm, 0x528))
                {
                    trackedFm = fm;
                    trackedChar = charRec;
                    if (IsLeashableNazgulRecord(charRec))
                        TrackActiveWkFm(fm);

                    // Disable Uruk SuperJump (AIComp+0x692) on boss summons so Bosses spawn cleanly on ground
                    if (IsReadable(reqAddr + 0xAC, 1))
                        *reinterpret_cast<std::uint8_t*>(reqAddr + 0xAC) = 0;

                    auto fnGetAiTpl = ResolveFn<void*(__fastcall*)(void*)>(Rva::GetFmAITemplate);
                    if (fnGetAiTpl)
                        aiTemplate = reinterpret_cast<Address>(fnGetAiTpl(reinterpret_cast<void*>(fm)));

                    Address bundleAddr = 0;
                    auto fnGetBundle = ResolveFn<void*(__fastcall*)(void*)>(Rva::GetCharacterBundle);
                    if (fnGetBundle)
                        bundleAddr = reinterpret_cast<Address>(fnGetBundle(reinterpret_cast<void*>(charRec)));
                    void* mgr = GetLiveBundleMgr();
                    if (mgr && bundleAddr)
                        RequestBundleIfNeeded(mgr, bundleAddr, 100, "QueueFmSpawn");
                    EnsureAllBossWeaponDynamicBundles("QueueFmSpawn", 100);

                    readyInRam = (mgr && bundleAddr && g_origIsBundleLoaded)
                        ? g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(bundleAddr))
                        : false;
                    weaponReady = (g_tgRecords.charSauronWar && charRec == g_tgRecords.charSauronWar)
                        ? IsSauronMaceDynamicLoaded()
                        : ((g_tgRecords.charHelm && charRec == g_tgRecords.charHelm)
                            ? IsHelmHammerDynamicLoaded()
                            : ((g_tgRecords.charSuladan && charRec == g_tgRecords.charSuladan)
                                ? IsSulSwordDynamicLoaded()
                                : (((g_tgRecords.charTwin1 && charRec == g_tgRecords.charTwin1) ||
                                    (g_tgRecords.charTwin2 && charRec == g_tgRecords.charTwin2))
                                    ? IsSickleChainDynamicLoaded()
                                    : ((g_tgRecords.charIsildur && charRec == g_tgRecords.charIsildur)
                                        ? IsIsSwordDynamicLoaded()
                                        : ((g_tgRecords.charWitchKing && charRec == g_tgRecords.charWitchKing)
                                            ? IsWkMaceDynamicLoaded()
                                            : IsWhipDynamicLoaded())))));
                    AutoRepairBossFmForSpawn(fm, "QueueFmSpawnAutoRepair");
                    InspectAndEnsureBossInventory(fm, "QueueFmSpawnExecute", false);
                }
            }
        }

        void* res = g_origQueueFmSpawnExecute ? g_origQueueFmSpawnExecute(req) : nullptr;
        if (trackedFm)
        {
            g_forceImmediateSiegeScan.store(true, std::memory_order_release);
            if (res && trackedChar)
                RegisterSpawnedBossEntity(reinterpret_cast<Address>(res), trackedFm, trackedChar);
            CF_LOG_VERBOSE(
                "Captain Forms: QueueFmSpawnExecute boss fm=0x%llx (%s), aiTpl=0x%llx (%s), superJump=0, bundleLoaded=%d, weaponLoaded=%d -> retEntity=0x%llx",
                static_cast<unsigned long long>(trackedFm),
                ReadRecordName(trackedChar).c_str(),
                static_cast<unsigned long long>(aiTemplate),
                ReadRecordName(aiTemplate).c_str(),
                readyInRam ? 1 : 0,
                weaponReady ? 1 : 0,
                static_cast<unsigned long long>(reinterpret_cast<Address>(res)));
        }
        return res;
    }

    __declspec(noinline) bool IsPlayerEntitySafe(Address ent)
    {
        if (!ent)
            return false;
        const Address base = g_gameBase.load(std::memory_order_relaxed);
        if (!base)
            return false;
        __try
        {
            const Address begin = *reinterpret_cast<const Address*>(base + Rva::GlobalPlayerEntityBegin);
            const Address end = *reinterpret_cast<const Address*>(base + Rva::GlobalPlayerEntityEnd);
            if (!FastPtrOk(reinterpret_cast<const void*>(begin)) || end <= begin || end - begin > 0x100)
                return false;
            const std::size_t count = (end - begin) / sizeof(Address);
            for (std::size_t i = 0; i < count; ++i)
            {
                if (*reinterpret_cast<const Address*>(begin + i * sizeof(Address)) == ent)
                    return true;
            }
            return false;
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            return false;
        }
    }

    __declspec(noinline) bool TryCheckFriendlyBossPairSafe(
        const void* victimCombatComp,
        const void* attackerCharEntity)
    {
        __try
        {
            const Address victimCc = reinterpret_cast<Address>(victimCombatComp);
            const Address victimEnt = *reinterpret_cast<const Address*>(victimCc + 0x48);
            const Address attackerEnt = reinterpret_cast<Address>(attackerCharEntity);
            if (!FastPtrOk(reinterpret_cast<const void*>(victimEnt)) ||
                !FastPtrOk(reinterpret_cast<const void*>(attackerEnt)))
            {
                return false;
            }

            if (!IsFastSpawnedBossEnt(victimEnt) && !IsFastSpawnedBossEnt(attackerEnt))
                return false;

            const Address vAlign = *reinterpret_cast<const Address*>(victimEnt + 0x2410);
            const Address aAlign = *reinterpret_cast<const Address*>(attackerEnt + 0x2410);
            // v0.9.0: Allow opposing Fight Pit duelists (Duelist_A vs Duelist_B/C) to damage each other even if isFollower=1!
            auto isDuelist = [](Address al) -> bool
            {
                return al != 0 && (al == g_tgRecords.alignDuelistA ||
                                   al == g_tgRecords.alignDuelistB ||
                                   al == g_tgRecords.alignDuelistC);
            };
            if (isDuelist(vAlign) && isDuelist(aAlign) && vAlign != aAlign)
                return false;

            const bool vFriendly = (*reinterpret_cast<const std::uint8_t*>(victimEnt + 0x23B8) != 0) ||
                IsFriendlyAlignmentFast(vAlign);
            if (!vFriendly)
                return false;

            const bool aFriendly = IsPlayerEntitySafe(attackerEnt) ||
                (*reinterpret_cast<const std::uint8_t*>(attackerEnt + 0x23B8) != 0) ||
                IsFriendlyAlignmentFast(aAlign);
            return aFriendly;
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            return false;
        }
    }

    __declspec(noinline) bool TryShouldBlockBossDamageInfoSafe(
        const void* victimCombatComp,
        const void* dmgInfo)
    {
        __try
        {
            const Address victimCc = reinterpret_cast<Address>(victimCombatComp);
            const Address victimEnt = *reinterpret_cast<const Address*>(victimCc + 0x48);
            if (!FastPtrOk(reinterpret_cast<const void*>(victimEnt)) || !IsFastSpawnedBossEnt(victimEnt))
                return false;

            const Address dmgPtr = reinterpret_cast<Address>(dmgInfo);
            const Address atkCc = *reinterpret_cast<const Address*>(dmgPtr + 0x20);
            if (!FastPtrOk(reinterpret_cast<const void*>(atkCc)))
                return false;
            const Address attackerEnt = *reinterpret_cast<const Address*>(atkCc + 0x48);
            if (!FastPtrOk(reinterpret_cast<const void*>(attackerEnt)) || attackerEnt == victimEnt)
                return false;

            const Address vAlign = *reinterpret_cast<const Address*>(victimEnt + 0x2410);
            const Address aAlign = *reinterpret_cast<const Address*>(attackerEnt + 0x2410);
            const Address vSlot4 = *reinterpret_cast<const Address*>(victimEnt + 0x2EE0);
            const Address aSlot4 = *reinterpret_cast<const Address*>(attackerEnt + 0x2EE0);
            auto isDuelist = [](Address al) -> bool
            {
                return al != 0 && (al == g_tgRecords.alignDuelistA ||
                                   al == g_tgRecords.alignDuelistB ||
                                   al == g_tgRecords.alignDuelistC);
            };
            const Address vEffDuel = isDuelist(vAlign) ? vAlign : (isDuelist(vSlot4) ? vSlot4 : 0);
            const Address aEffDuel = isDuelist(aAlign) ? aAlign : (isDuelist(aSlot4) ? aSlot4 : 0);
            if (vEffDuel && aEffDuel && vEffDuel != aEffDuel)
                return false;

            const bool vFriendly = (*reinterpret_cast<const std::uint8_t*>(victimEnt + 0x23B8) != 0) ||
                IsFriendlyAlignmentFast(vAlign);
            if (!vFriendly)
                return false;

            return IsPlayerEntitySafe(attackerEnt) ||
                (*reinterpret_cast<const std::uint8_t*>(attackerEnt + 0x23B8) != 0) ||
                IsFriendlyAlignmentFast(aAlign);
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            return false;
        }
    }

    std::atomic<ULONGLONG> g_lastDmgBlkLogTick{ 0 };
    std::atomic<int> g_dmgBlkLogCount{ 0 };

    void LogBossDmgBlockedThrottled(const char* via, Address victimEnt, Address attackerEnt)
    {
        const ULONGLONG now = GetTickCount64();
        const ULONGLONG prev = g_lastDmgBlkLogTick.load(std::memory_order_relaxed);
        if (now - prev < 1500ULL)
            return;
        if (g_dmgBlkLogCount.load(std::memory_order_relaxed) >= 30)
            return;
        g_lastDmgBlkLogTick.store(now, std::memory_order_relaxed);
        g_dmgBlkLogCount.fetch_add(1, std::memory_order_relaxed);
        Address vAlign = 0, aAlign = 0;
        TryReadDirectSafe(victimEnt + 0x2410, vAlign);
        TryReadDirectSafe(attackerEnt + 0x2410, aAlign);
        CF_LOG_VERBOSE(
            "Captain Forms: [BARANOR-DMG-BLK] via=%s isPlayer=%d victim=0x%llx(vAlign=%s) atk=0x%llx(aAlign=%s)",
            via ? via : "?",
            IsPlayerEntitySafe(attackerEnt) ? 1 : 0,
            static_cast<unsigned long long>(victimEnt),
            vAlign ? ReadRecordName(vAlign).c_str() : "null",
            static_cast<unsigned long long>(attackerEnt),
            aAlign ? ReadRecordName(aAlign).c_str() : "null");
    }

    std::atomic<ULONGLONG> g_lastSdbDbgTick{ 0 };
    std::atomic<int> g_sdbDbgLogCount{ 0 };

    __declspec(noinline) bool TryShouldBlockSdbSafe(
        const void* victimCombatComp,
        const void* arg2,
        const void* arg4,
        Address& outVictimEnt,
        bool& outViaArg4)
    {
        outVictimEnt = 0;
        outViaArg4 = false;
        __try
        {
            const Address victimCc = reinterpret_cast<Address>(victimCombatComp);
            const Address victimEnt = *reinterpret_cast<const Address*>(victimCc + 0x48);
            if (!FastPtrOk(reinterpret_cast<const void*>(victimEnt)) || !IsFastSpawnedBossEnt(victimEnt))
                return false;

            const Address vAlign = *reinterpret_cast<const Address*>(victimEnt + 0x2410);
            const Address vSlot4 = *reinterpret_cast<const Address*>(victimEnt + 0x2EE0);
            const bool vFriendly = (*reinterpret_cast<const std::uint8_t*>(victimEnt + 0x23B8) != 0) ||
                IsFriendlyAlignmentFast(vAlign);
            if (!vFriendly)
                return false;

            auto isDuelist = [](Address al) -> bool
            {
                return al != 0 && (al == g_tgRecords.alignDuelistA ||
                                   al == g_tgRecords.alignDuelistB ||
                                   al == g_tgRecords.alignDuelistC);
            };
            const Address vEffDuel = isDuelist(vAlign) ? vAlign : (isDuelist(vSlot4) ? vSlot4 : 0);

            // NEVER dereference arg2 + 0x23B8! arg2 (rdx) is a GameDB pointer (e.g. Character.Alignments / record), NOT CCharacter*!
            const Address a2 = reinterpret_cast<Address>(arg2);
            if (a2 != 0 && ((g_tgRecords.alignPlayer && a2 == g_tgRecords.alignPlayer) || IsFriendlyAlignmentFast(a2)))
            {
                if (!vEffDuel || a2 == vEffDuel)
                {
                    outVictimEnt = victimEnt;
                    outViaArg4 = false;
                    return true;
                }
            }

            // Check arg4 (r9) ONLY when it is a verified CCombatComp* whose +0x48 entity vtable lives in game image!
            const Address arg4Addr = reinterpret_cast<Address>(arg4);
            if (arg4Addr != 0 && FastPtrOk(reinterpret_cast<const void*>(arg4Addr)) && ((arg4Addr & 7u) == 0u))
            {
                const Address base = g_gameBase.load(std::memory_order_relaxed);
                const Address imgEnd = g_gameImageEnd.load(std::memory_order_relaxed);
                const Address attackerEnt = *reinterpret_cast<const Address*>(arg4Addr + 0x48);
                if (attackerEnt != 0 && attackerEnt != victimEnt &&
                    FastPtrOk(reinterpret_cast<const void*>(attackerEnt)) && ((attackerEnt & 7u) == 0u))
                {
                    const Address aVt = *reinterpret_cast<const Address*>(attackerEnt);
                    if (base != 0 && (imgEnd <= base || (aVt >= base && aVt < imgEnd)))
                    {
                        const Address aAlign = *reinterpret_cast<const Address*>(attackerEnt + 0x2410);
                        const Address aSlot4 = *reinterpret_cast<const Address*>(attackerEnt + 0x2EE0);
                        const Address aEffDuel = isDuelist(aAlign) ? aAlign : (isDuelist(aSlot4) ? aSlot4 : 0);
                        if (vEffDuel && aEffDuel && vEffDuel != aEffDuel)
                            return false;

                        const bool aIsPlayer = IsPlayerEntitySafe(attackerEnt);
                        const bool aIsFriendly = aIsPlayer ||
                            (*reinterpret_cast<const std::uint8_t*>(attackerEnt + 0x23B8) != 0) ||
                            IsFriendlyAlignmentFast(aAlign);
                        if (aIsFriendly)
                        {
                            outVictimEnt = victimEnt;
                            outViaArg4 = true;
                            return true;
                        }
                    }
                }
            }
            return false;
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            return false;
        }
    }

    bool __fastcall Hooked_ShouldDamageByAlignment(
        void* victimCombatComp,
        void* attackerCharEntity,
        void* arg3,
        void* attackData)
    {
        // v0.14.6-dev: Surgical Poison/friendly knockdown block BEFORE 0xFAF18 (PoisonLvl1_POST).
        // NEVER reads arg2+0x23B8 (rdx is a GameDB pointer, NOT CCharacter*).
        // Only returns false when arg2 is Player/friendly alignment OR arg4 (r9) is a verified Player/ally CCombatComp*.
        if (g_runtimeHooksReady.load(std::memory_order_relaxed) &&
            FastPtrOk(victimCombatComp) &&
            g_fastFriendlyAlignCount > 0)
        {
            Address vEnt = 0;
            bool viaArg4 = false;
            if (TryShouldBlockSdbSafe(victimCombatComp, attackerCharEntity, attackData, vEnt, viaArg4))
            {
                const ULONGLONG now = GetTickCount64();
                const ULONGLONG prev = g_lastSdbDbgTick.load(std::memory_order_relaxed);
                if (now - prev >= 1200ULL && g_sdbDbgLogCount.load(std::memory_order_relaxed) < 10)
                {
                    g_lastSdbDbgTick.store(now, std::memory_order_relaxed);
                    g_sdbDbgLogCount.fetch_add(1, std::memory_order_relaxed);
                    const Address a2 = reinterpret_cast<Address>(attackerCharEntity);
                    std::string a2Name = a2 ? ReadRecordName(a2) : std::string();
                    CF_LOG_VERBOSE(
                        "Captain Forms: [SDB-DBG] BLK via=%s victim=0x%llx arg2=0x%llx(%s)",
                        viaArg4 ? "arg4" : "arg2",
                        static_cast<unsigned long long>(vEnt),
                        static_cast<unsigned long long>(a2),
                        a2Name.empty() ? "?" : a2Name.c_str());
                }
                return false;
            }
        }
        return g_origShouldDamageByAlignment
            ? g_origShouldDamageByAlignment(victimCombatComp, attackerCharEntity, arg3, attackData)
            : true;
    }

    void __fastcall Hooked_ApplyDamageInternal(void* victimCombatComp, void* dmgInfo)
    {
        if (g_runtimeHooksReady.load(std::memory_order_relaxed) &&
            FastPtrOk(victimCombatComp) &&
            FastPtrOk(dmgInfo) &&
            g_fastFriendlyAlignCount > 0 &&
            TryShouldBlockBossDamageInfoSafe(victimCombatComp, dmgInfo))
        {
            Address vEnt = 0, aCc = 0, aEnt = 0;
            TryReadDirectSafe(reinterpret_cast<Address>(victimCombatComp) + 0x48, vEnt);
            TryReadDirectSafe(reinterpret_cast<Address>(dmgInfo) + 0x20, aCc);
            if (FastPtrOk(reinterpret_cast<const void*>(aCc)))
                TryReadDirectSafe(aCc + 0x48, aEnt);
            LogBossDmgBlockedThrottled("AD", vEnt, aEnt);
            return;
        }
        if (g_origApplyDamageInternal)
            g_origApplyDamageInternal(victimCombatComp, dmgInfo);
    }

    __declspec(noinline) std::uint32_t TryReadPlayerTickSafe(const void* player)
    {
        __try
        {
            return *reinterpret_cast<const std::uint32_t*>(reinterpret_cast<Address>(player) + 0x3160);
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            return 1u;
        }
    }

    __declspec(noinline) bool TryWriteLevelRewardsSafe(Address dst, Address donorBegin, Address donorEnd)
    {
        __try
        {
            *reinterpret_cast<Address*>(dst + 0x1F8) = donorBegin;
            *reinterpret_cast<Address*>(dst + 0x200) = donorEnd;
            return true;
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            return false;
        }
    }

    __declspec(noinline) void RunGarrisonTraitLockFixSafe()
    {
        Address dst = g_targetCaptain.load();
        if (!dst)
            dst = Mod::GetLiveCaptain();
        if (!dst || !FastPtrOk(reinterpret_cast<const void*>(dst)) || ((dst & 7u) != 0u))
        {
            g_lastAction = "Garrison Trait-Lock Fix: no valid selected captain (open Details or click Capture).";
            return;
        }

        std::uint64_t dstFlags = 0;
        Address dstBegin = 0, dstEnd = 0;
        if (!TryReadDirectSafe(dst + FmOffset::Flags, dstFlags) ||
            !TryReadDirectSafe(dst + 0x1F8, dstBegin) ||
            !TryReadDirectSafe(dst + 0x200, dstEnd))
        {
            g_lastAction = "Garrison Trait-Lock Fix: failed reading target FactionMember.";
            return;
        }
        if ((dstFlags & (1ULL << 27)) == 0)
        {
            g_lastAction = "Garrison Trait-Lock Fix: target is not a Player Follower (bit 27 == 0).";
            return;
        }
        if (dstBegin != 0)
        {
            g_lastAction = "Garrison Trait-Lock Fix: target already has Level Rewards (+0x1F8 != null).";
            return;
        }

        auto isValidDonor = [&](Address cand, Address& outBegin, Address& outEnd) -> bool
        {
            if (!cand || cand == dst || !FastPtrOk(reinterpret_cast<const void*>(cand)) || ((cand & 7u) != 0u))
                return false;
            std::uint64_t cFlags = 0;
            Address cBegin = 0, cEnd = 0;
            if (!TryReadDirectSafe(cand + FmOffset::Flags, cFlags) ||
                !TryReadDirectSafe(cand + 0x1F8, cBegin) ||
                !TryReadDirectSafe(cand + 0x200, cEnd))
                return false;
            if ((cFlags & (1ULL << 27)) == 0 || cBegin == 0 || cEnd < cBegin)
                return false;
            if (!FastPtrOk(reinterpret_cast<const void*>(cBegin)))
                return false;
            outBegin = cBegin;
            outEnd = cEnd;
            return true;
        };

        Address donor = 0, donorBegin = 0, donorEnd = 0;
        // 1) Check tracked Boss FMs & recent WK FMs
        {
            std::lock_guard<std::mutex> lock(g_wkTrackMutex);
            for (const auto& entry : g_trackedBossEntities)
            {
                if (isValidDonor(entry.fm, donorBegin, donorEnd))
                {
                    donor = entry.fm;
                    break;
                }
            }
            if (!donor)
            {
                for (Address fm : g_recentWkFms)
                {
                    if (isValidDonor(fm, donorBegin, donorEnd))
                    {
                        donor = fm;
                        break;
                    }
                }
            }
        }
        // 2) Fallback: scan active faction pool via dst's FactionRecord
        if (!donor)
        {
            const Address base = g_gameBase;
            auto fnGetCtx = ResolveFn<void*(__fastcall*)(void*, void*)>(Rva::GetArmyContext);
            Address gm = 0, fs = 0, facRec = 0;
            if (base && fnGetCtx &&
                TryReadDirectSafe(base + Rva::GlobalGameManagerPtr, gm) && FastPtrOk(reinterpret_cast<const void*>(gm)) &&
                TryReadDirectSafe(gm + 0x6C68, fs) && FastPtrOk(reinterpret_cast<const void*>(fs)) &&
                TryReadDirectSafe(dst + FmOffset::FactionRecord, facRec) && FastPtrOk(reinterpret_cast<const void*>(facRec)))
            {
                const Address ctxAddr = reinterpret_cast<Address>(fnGetCtx(reinterpret_cast<void*>(fs + 0x98), reinterpret_cast<void*>(facRec)));
                Address pool = 0, begin = 0, end = 0;
                if (FastPtrOk(reinterpret_cast<const void*>(ctxAddr)) &&
                    TryReadDirectSafe(ctxAddr + 0x20, pool) && FastPtrOk(reinterpret_cast<const void*>(pool)) &&
                    TryReadDirectSafe(pool + 0x18, begin) && TryReadDirectSafe(pool + 0x20, end) &&
                    FastPtrOk(reinterpret_cast<const void*>(begin)) && end > begin)
                {
                    std::size_t count = (end - begin) / sizeof(Address);
                    if (count > 1024) count = 1024;
                    for (std::size_t i = 0; i < count; ++i)
                    {
                        Address cand = 0;
                        if (TryReadDirectSafe(begin + i * sizeof(Address), cand) &&
                            isValidDonor(cand, donorBegin, donorEnd))
                        {
                            donor = cand;
                            break;
                        }
                    }
                }
            }
        }

        if (!donor)
        {
            g_lastAction = "Garrison Trait-Lock Fix: no valid follower donor found (+0x1F8 != null).";
            return;
        }

        const bool wrote = TryWriteLevelRewardsSafe(dst, donorBegin, donorEnd);

        if (wrote)
        {
            g_lastAction = "Garrison Trait-Lock Fix applied! Copied Level Rewards from valid follower donor.";
            CF_LOG_VERBOSE(
                "Captain Forms: [GARRISON-FIX] ok=1 dst=0x%llx donor=0x%llx begin=0x%llx end=0x%llx",
                static_cast<unsigned long long>(dst),
                static_cast<unsigned long long>(donor),
                static_cast<unsigned long long>(donorBegin),
                static_cast<unsigned long long>(donorEnd));
        }
        else
        {
            g_lastAction = "Garrison Trait-Lock Fix: SEH exception while writing +0x1F8/+0x200.";
            ModLoader::LogAPI::GetSingleton()->Log(
                "Captain Forms: [GARRISON-FIX] ok=0 (SEH) dst=0x%llx",
                static_cast<unsigned long long>(dst));
        }
    }

    void __fastcall Hooked_PlayerUpdate(void* player, void* updateCtx)
    {
        g_puCallCount.fetch_add(1u, std::memory_order_relaxed);
        if (g_runtimeHooksReady.load(std::memory_order_relaxed) && FastPtrOk(player))
        {
            if (g_pendingGarrisonFix.exchange(false, std::memory_order_acq_rel))
                RunGarrisonTraitLockFixSafe();
            if (!g_weaponsPreloadDone.load(std::memory_order_relaxed) && GetLiveDynResMgr() != nullptr)
                EnsureAllBossWeaponDynamicBundles("Warmup", 1000);
            if (g_autoTeleportTickDue.load(std::memory_order_relaxed) ||
                (TryReadPlayerTickSafe(player) & 15u) == 0u)
            {
                Mod::RunMainThreadPeriodicTasks(reinterpret_cast<Address>(player), "PU");
            }
        }
        if (g_origPlayerUpdate)
            g_origPlayerUpdate(player, updateCtx);
    }

    __declspec(noinline) void OnPlayerCombatTickSlow()
    {
        if (g_runtimeHooksReady.load(std::memory_order_relaxed))
            Mod::RunMainThreadPeriodicTasks(0, "PT");
    }

    void __fastcall Hooked_PlayerCombatTick(void* playerCombatComp)
    {
        g_ptCallCount.fetch_add(1u, std::memory_order_relaxed);
        if (g_autoTeleportTickDue.load(std::memory_order_relaxed))
            OnPlayerCombatTickSlow();
        if (g_origPlayerCombatTick)
            g_origPlayerCombatTick(playerCombatComp);
    }

    bool __fastcall Hooked_SetMountCore(void* thisObj, void* seat, void* rider, void* mount)
    {
        if (g_runtimeHooksReady.load(std::memory_order_relaxed) &&
            (g_tgRecords.charSauronWar || g_tgRecords.charAnnatar) &&
            (FastPtrOk(rider) || FastPtrOk(mount)))
        {
            const Address riderAddr = reinterpret_cast<Address>(rider);
            const Address mountAddr = reinterpret_cast<Address>(mount);
            bool hitSauronWar = false;
            {
                std::lock_guard<std::mutex> lock(g_wkTrackMutex);
                for (const auto& entry : g_trackedBossEntities)
                {
                    if (((g_tgRecords.charSauronWar && entry.charRec == g_tgRecords.charSauronWar) ||
                         (g_tgRecords.charAnnatar && entry.charRec == g_tgRecords.charAnnatar)) &&
                        ((riderAddr && entry.ent == riderAddr) || (mountAddr && entry.ent == mountAddr)))
                    {
                        hitSauronWar = true;
                        break;
                    }
                }
            }
            if (hitSauronWar)
            {
                if (g_setMountBlockLogs.fetch_add(1, std::memory_order_relaxed) < 16)
                {
                    CF_LOG_VERBOSE(
                        "Captain Forms: [SAURON/ANNATAR] SetMountCore blocked rider=0x%llx mount=0x%llx (anti-mount rig guard)",
                        static_cast<unsigned long long>(riderAddr),
                        static_cast<unsigned long long>(mountAddr));
                }
                return false;
            }
        }
        if (g_runtimeHooksReady.load(std::memory_order_relaxed) &&
            g_tgRecords.charTypeNazgul &&
            FastPtrOk(rider) &&
            FastPtrOk(mount) &&
            rider != mount)
        {
            Address riderType = 0;
            Address mountType = 0;
            const Address riderAddr = reinterpret_cast<Address>(rider);
            const Address mountAddr = reinterpret_cast<Address>(mount);
            if (TryReadDirectSafe(riderAddr + 0x2B20, riderType) &&
                TryReadDirectSafe(mountAddr + 0x2B20, mountType) &&
                riderType == g_tgRecords.charTypeNazgul &&
                mountType == g_tgRecords.charTypeNazgul)
            {
                if (g_tgRecords.charTwin2)
                    RegisterSpawnedBossEntity(mountAddr, 0, g_tgRecords.charTwin2);
                RecordPairedTwin(riderAddr, mountAddr);
                g_forceImmediateSiegeScan.store(true, std::memory_order_release);
                if (g_setMountBlockLogs.fetch_add(1, std::memory_order_relaxed) < 16)
                {
                    CF_LOG_VERBOSE(
                        "Captain Forms: SetMountCore blocked Nazgul-on-Nazgul rider=0x%llx mount=0x%llx (prevents RidingWarg freeze!)",
                        static_cast<unsigned long long>(riderAddr),
                        static_cast<unsigned long long>(mountAddr));
                }
                return false;
            }
        }
        return g_origSetMountCore ? g_origSetMountCore(thisObj, seat, rider, mount) : false;
    }

    Address FindLivePairedTwin2ForRider(Address riderAddr)
    {
        const Address base = g_gameBase.load(std::memory_order_relaxed);
        const Address imgEnd = g_gameImageEnd.load(std::memory_order_relaxed);
        if (!riderAddr || !base || !g_tgRecords.charTypeNazgul)
            return 0;
        std::array<PairedTwin, 16> snap{};
        {
            std::lock_guard<std::mutex> lock(g_wkTrackMutex);
            snap = g_pairedTwins;
        }
        for (const auto& p : snap)
        {
            if (p.twin1 != riderAddr || !p.twin2 || p.twin2 == riderAddr)
                continue;
            const Address t2 = p.twin2;
            if (!FastPtrOk(reinterpret_cast<const void*>(t2)))
                continue;
            Address vt = 0;
            if (!TryReadDirectSafe(t2, vt) || !FastPtrOk(reinterpret_cast<const void*>(vt)))
                continue;
            if (imgEnd > base && (vt < base || vt >= imgEnd))
                continue;
            Address cType = 0;
            std::uint8_t aiAlive = 0;
            Address combatObj = 0;
            std::uint8_t isDead = 0;
            if (!TryReadDirectSafe(t2 + 0x2B20, cType) || cType != g_tgRecords.charTypeNazgul)
                continue;
            if (!TryReadDirectSafe(t2 + 0x2E71, aiAlive) || aiAlive == 0)
                continue;
            if (!TryReadDirectSafe(t2 + 0x26A8, combatObj) || !FastPtrOk(reinterpret_cast<const void*>(combatObj)))
                continue;
            if (TryReadDirectSafe(combatObj + 0x4A0, isDead) && isDead != 0)
                continue;
            return t2;
        }
        return 0;
    }

    void* __fastcall Hooked_SpawnMountForRider(void* riderEntity, void* mountAiTemplateRec)
    {
        if (g_runtimeHooksReady.load(std::memory_order_relaxed) &&
            g_tgRecords.aiTplTwin2 &&
            FastPtrOk(riderEntity) &&
            reinterpret_cast<Address>(mountAiTemplateRec) == g_tgRecords.aiTplTwin2)
        {
            const Address riderAddr = reinterpret_cast<Address>(riderEntity);
            const Address existingTwin2 = FindLivePairedTwin2ForRider(riderAddr);
            if (existingTwin2 != 0)
            {
                if (g_spawnMountDedupLogs.fetch_add(1, std::memory_order_relaxed) < 16)
                {
                    CF_LOG_VERBOSE(
                        "Captain Forms v0.8.3: SpawnMountForRider blocked duplicate Twin_2 for rider=0x%llx (existing=0x%llx alive!)",
                        static_cast<unsigned long long>(riderAddr),
                        static_cast<unsigned long long>(existingTwin2));
                }
                return nullptr;
            }
            void* created = g_origSpawnMountForRider ? g_origSpawnMountForRider(riderEntity, mountAiTemplateRec) : nullptr;
            if (created)
            {
                const Address twin2Addr = reinterpret_cast<Address>(created);
                if (g_tgRecords.charTwin2)
                    RegisterSpawnedBossEntity(twin2Addr, 0, g_tgRecords.charTwin2);
                RecordPairedTwin(riderAddr, twin2Addr);
            }
            return created;
        }
        return g_origSpawnMountForRider ? g_origSpawnMountForRider(riderEntity, mountAiTemplateRec) : nullptr;
    }

    int MatchPrivateBossVoiceKey(Address k, bool muteAll)
    {
        for (std::size_t i = 0; i < g_tgRecords.bossVoiceKeys.size(); ++i)
        {
            if (g_tgRecords.bossVoiceKeys[i] && k == g_tgRecords.bossVoiceKeys[i])
            {
                const int owner = static_cast<int>(g_tgRecords.bossVoiceKeyOwner[i]);
                if (muteAll)
                    return owner;
                if (owner >= 0 && owner < 11 && g_bossVoiceMuted[owner].load(std::memory_order_relaxed))
                    return owner;
                if (owner == 99)
                {
                    for (int nb = 1; nb < 6; ++nb)
                    {
                        if (g_bossVoiceMuted[nb].load(std::memory_order_relaxed))
                            return owner;
                    }
                }
                return -1;
            }
        }
        return -1;
    }

    __declspec(noinline) bool TryDispatchAudioKeySafe(void* audioHookSys, Address keyRec, std::uint32_t srcId)
    {
        __try
        {
            g_origDispatchAudioKey(audioHookSys, reinterpret_cast<void*>(keyRec), srcId, 0);
            return true;
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            return false;
        }
    }

    // v0.9.3: 0x02CEBB0 filters ONLY the 10 private Boss voice keys (NO shared srcId collision!).
    void __fastcall Hooked_DispatchAudioKey(void* audioHookSys, void* keyRec, std::uint32_t srcId, std::uint32_t tgtId)
    {
        if (audioHookSys && !g_audioHookSys.load(std::memory_order_relaxed))
            g_audioHookSys.store(audioHookSys, std::memory_order_release);
        if (g_anyBossVoiceMuted.load(std::memory_order_relaxed) && keyRec)
        {
            const Address k = reinterpret_cast<Address>(keyRec);
            const bool muteAll = g_muteAllBossVoices.load(std::memory_order_relaxed);
            const int hitBoss = MatchPrivateBossVoiceKey(k, muteAll);
            if (hitBoss >= 0)
            {
                g_voMuteBlockedCount.fetch_add(1u, std::memory_order_relaxed);
                if (g_voMuteDbgLogs.load(std::memory_order_relaxed) < 16)
                {
                    const int n = g_voMuteDbgLogs.fetch_add(1, std::memory_order_relaxed);
                    if (n < 16)
                    {
                        CF_LOG_VERBOSE(
                            "Captain Forms: [VO-MUTE-DBG] blocked via=key2bb0 boss=%d srcId=%u key=0x%llx (%s) muteAll=%d",
                            hitBoss, srcId, static_cast<unsigned long long>(k),
                            ReadRecordName(k).c_str(), muteAll ? 1 : 0);
                    }
                }
                return;
            }
        }
        if (g_origDispatchAudioKey)
            g_origDispatchAudioKey(audioHookSys, keyRec, srcId, tgtId);
    }

    // v0.9.3: Shared pointer-exact mute helper for 0x02CE234 (evt8), 0x0790BD0 (evt9+direct), and 0x07B096C (evt1 Lua).
    bool ShouldMuteBossEntityAudio(const char* rvaTag, void* keyRec, void* srcEntity)
    {
        if (!g_anyBossVoiceMuted.load(std::memory_order_relaxed) || !keyRec)
            return false;
        const Address k = reinterpret_cast<Address>(keyRec);
        const bool muteAll = g_muteAllBossVoices.load(std::memory_order_relaxed);
        const int privBoss = MatchPrivateBossVoiceKey(k, muteAll);
        const Address srcAddr = reinterpret_cast<Address>(srcEntity);
        const int entBoss = srcAddr ? GetFastBossIdxByEntity(srcAddr) : -1;
        const bool entMuted = (entBoss >= 0 && entBoss < 11 &&
            (muteAll || g_bossVoiceMuted[entBoss].load(std::memory_order_relaxed)));
        const bool isVoiceKey = IsCachedVoiceKeyRec(k);
        const bool shouldBlock = (privBoss >= 0) || (entMuted && isVoiceKey);

        if (entMuted && g_vo790DbgLogs.load(std::memory_order_relaxed) < 15)
        {
            const int n = g_vo790DbgLogs.fetch_add(1, std::memory_order_relaxed);
            if (n < 15)
            {
                CF_LOG_VERBOSE(
                    "Captain Forms: [VO-790-DBG] rva=%s boss=%d ent=0x%llx key=0x%llx (%s) blocked=%d muteAll=%d",
                    rvaTag ? rvaTag : "?", entBoss,
                    static_cast<unsigned long long>(srcAddr),
                    static_cast<unsigned long long>(k),
                    ReadRecordName(k).c_str(),
                    shouldBlock ? 1 : 0,
                    muteAll ? 1 : 0);
            }
        }
        if (shouldBlock)
        {
            g_voMuteBlockedCount.fetch_add(1u, std::memory_order_relaxed);
            if (g_voMuteDbgLogs.load(std::memory_order_relaxed) < 16)
            {
                const int n = g_voMuteDbgLogs.fetch_add(1, std::memory_order_relaxed);
                if (n < 16)
                {
                    CF_LOG_VERBOSE(
                        "Captain Forms: [VO-MUTE-DBG] blocked via=%s boss=%d ent=0x%llx key=0x%llx (%s) muteAll=%d",
                        rvaTag ? rvaTag : "?",
                        (privBoss >= 0) ? privBoss : entBoss,
                        static_cast<unsigned long long>(srcAddr),
                        static_cast<unsigned long long>(k),
                        ReadRecordName(k).c_str(),
                        muteAll ? 1 : 0);
                }
            }
        }
        return shouldBlock;
    }

    inline bool IsWkShowdownBlockedBySiegeOrThrone()
    {
        if (g_siegeLatchedForMap.load(std::memory_order_relaxed) ||
            g_siegeTickActive.load(std::memory_order_relaxed) ||
            g_thronePausedActive.load(std::memory_order_relaxed))
            return true;
        const Address base = g_gameBase.load(std::memory_order_relaxed);
        return base && IsFortAssaultEnabledFlag(base);
    }

    std::uint32_t NextWkShowdownRand()
    {
        std::uint32_t x = g_wkShowdownRngState.load(std::memory_order_relaxed) ^ static_cast<std::uint32_t>(GetTickCount64());
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        if (x == 0)
            x = 0xA5A55A5Au;
        g_wkShowdownRngState.store(x, std::memory_order_relaxed);
        return x;
    }

    Address PickRandomWkShowdownDlg()
    {
        if (g_wkShowdownDlgCount == 0)
            return 0;
        std::lock_guard<std::mutex> lock(g_wkShowdownBagMutex);
        const int count = static_cast<int>(g_wkShowdownDlgCount);
        if (g_wkShowdownBagPos == 0 || g_wkShowdownBagPos >= g_wkShowdownDlgCount)
        {
            for (int i = 0; i < count; ++i)
                g_wkShowdownBag[static_cast<std::size_t>(i)] = i;
            for (int i = count - 1; i > 0; --i)
            {
                const int j = static_cast<int>(NextWkShowdownRand() % static_cast<std::uint32_t>(i + 1));
                std::swap(g_wkShowdownBag[static_cast<std::size_t>(i)], g_wkShowdownBag[static_cast<std::size_t>(j)]);
            }
            const int prev = g_wkShowdownLastIdx.load(std::memory_order_relaxed);
            if (count > 1 && g_wkShowdownBag[0] == prev)
            {
                const int swapIdx = 1 + static_cast<int>(NextWkShowdownRand() % static_cast<std::uint32_t>(count - 1));
                std::swap(g_wkShowdownBag[0], g_wkShowdownBag[static_cast<std::size_t>(swapIdx)]);
            }
            g_wkShowdownBagPos = 0;
        }
        const int idx = g_wkShowdownBag[g_wkShowdownBagPos++];
        g_wkShowdownLastIdx.store(idx, std::memory_order_relaxed);
        return g_wkShowdownDlgPool[static_cast<std::size_t>(idx)];
    }

    std::uint32_t NextIsildurShowdownRand()
    {
        std::uint32_t x = g_isildurShowdownRngState.load(std::memory_order_relaxed) ^ static_cast<std::uint32_t>(GetTickCount64());
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        if (x == 0)
            x = 0x3C6EF372u;
        g_isildurShowdownRngState.store(x, std::memory_order_relaxed);
        return x;
    }

    Address PickRandomIsildurShowdownDlg()
    {
        if (g_isildurShowdownDlgCount == 0)
            return 0;
        std::lock_guard<std::mutex> lock(g_isildurShowdownBagMutex);
        const int count = static_cast<int>(g_isildurShowdownDlgCount);
        if (g_isildurShowdownBagPos == 0 || g_isildurShowdownBagPos >= g_isildurShowdownDlgCount)
        {
            for (int i = 0; i < count; ++i)
                g_isildurShowdownBag[static_cast<std::size_t>(i)] = i;
            for (int i = count - 1; i > 0; --i)
            {
                const int j = static_cast<int>(NextIsildurShowdownRand() % static_cast<std::uint32_t>(i + 1));
                std::swap(g_isildurShowdownBag[static_cast<std::size_t>(i)], g_isildurShowdownBag[static_cast<std::size_t>(j)]);
            }
            const int prev = g_isildurShowdownLastIdx.load(std::memory_order_relaxed);
            if (count > 1 && g_isildurShowdownBag[0] == prev)
            {
                const int swapIdx = 1 + static_cast<int>(NextIsildurShowdownRand() % static_cast<std::uint32_t>(count - 1));
                std::swap(g_isildurShowdownBag[0], g_isildurShowdownBag[static_cast<std::size_t>(swapIdx)]);
            }
            g_isildurShowdownBagPos = 0;
        }
        const int idx = g_isildurShowdownBag[g_isildurShowdownBagPos++];
        g_isildurShowdownLastIdx.store(idx, std::memory_order_relaxed);
        return g_isildurShowdownDlgPool[static_cast<std::size_t>(idx)];
    }

    std::uint32_t NextSuladanShowdownRand()
    {
        std::uint32_t x = g_suladanShowdownRngState.load(std::memory_order_relaxed) ^ static_cast<std::uint32_t>(GetTickCount64());
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        if (x == 0)
            x = 0x27D4EB2Fu;
        g_suladanShowdownRngState.store(x, std::memory_order_relaxed);
        return x;
    }

    Address PickRandomSuladanShowdownDlg()
    {
        if (g_suladanShowdownDlgCount == 0)
            return 0;
        std::lock_guard<std::mutex> lock(g_suladanShowdownBagMutex);
        const int count = static_cast<int>(g_suladanShowdownDlgCount);
        if (g_suladanShowdownBagPos == 0 || g_suladanShowdownBagPos >= g_suladanShowdownDlgCount)
        {
            for (int i = 0; i < count; ++i)
                g_suladanShowdownBag[static_cast<std::size_t>(i)] = i;
            for (int i = count - 1; i > 0; --i)
            {
                const int j = static_cast<int>(NextSuladanShowdownRand() % static_cast<std::uint32_t>(i + 1));
                std::swap(g_suladanShowdownBag[static_cast<std::size_t>(i)], g_suladanShowdownBag[static_cast<std::size_t>(j)]);
            }
            const int prev = g_suladanShowdownLastIdx.load(std::memory_order_relaxed);
            if (count > 1 && g_suladanShowdownBag[0] == prev)
            {
                const int swapIdx = 1 + static_cast<int>(NextSuladanShowdownRand() % static_cast<std::uint32_t>(count - 1));
                std::swap(g_suladanShowdownBag[0], g_suladanShowdownBag[static_cast<std::size_t>(swapIdx)]);
            }
            g_suladanShowdownBagPos = 0;
        }
        const int idx = g_suladanShowdownBag[g_suladanShowdownBagPos++];
        g_suladanShowdownLastIdx.store(idx, std::memory_order_relaxed);
        return g_suladanShowdownDlgPool[static_cast<std::size_t>(idx)];
    }

    std::uint32_t NextHelmShowdownRand()
    {
        std::uint32_t x = g_helmShowdownRngState.load(std::memory_order_relaxed) ^ static_cast<std::uint32_t>(GetTickCount64());
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        if (x == 0)
            x = 0x165667B1u;
        g_helmShowdownRngState.store(x, std::memory_order_relaxed);
        return x;
    }

    Address PickRandomHelmShowdownDlg()
    {
        if (g_helmShowdownDlgCount == 0)
            return 0;
        std::lock_guard<std::mutex> lock(g_helmShowdownBagMutex);
        const int count = static_cast<int>(g_helmShowdownDlgCount);
        if (g_helmShowdownBagPos == 0 || g_helmShowdownBagPos >= g_helmShowdownDlgCount)
        {
            for (int i = 0; i < count; ++i)
                g_helmShowdownBag[static_cast<std::size_t>(i)] = i;
            for (int i = count - 1; i > 0; --i)
            {
                const int j = static_cast<int>(NextHelmShowdownRand() % static_cast<std::uint32_t>(i + 1));
                std::swap(g_helmShowdownBag[static_cast<std::size_t>(i)], g_helmShowdownBag[static_cast<std::size_t>(j)]);
            }
            const int prev = g_helmShowdownLastIdx.load(std::memory_order_relaxed);
            if (count > 1 && g_helmShowdownBag[0] == prev)
            {
                const int swapIdx = 1 + static_cast<int>(NextHelmShowdownRand() % static_cast<std::uint32_t>(count - 1));
                std::swap(g_helmShowdownBag[0], g_helmShowdownBag[static_cast<std::size_t>(swapIdx)]);
            }
            g_helmShowdownBagPos = 0;
        }
        const int idx = g_helmShowdownBag[g_helmShowdownBagPos++];
        g_helmShowdownLastIdx.store(idx, std::memory_order_relaxed);
        return g_helmShowdownDlgPool[static_cast<std::size_t>(idx)];
    }

    std::uint32_t NextSistersShowdownRand()
    {
        std::uint32_t x = g_sistersShowdownRngState.load(std::memory_order_relaxed) ^ static_cast<std::uint32_t>(GetTickCount64());
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        if (x == 0)
            x = 0x9FB21C65u;
        g_sistersShowdownRngState.store(x, std::memory_order_relaxed);
        return x;
    }

    Address PickRandomSistersShowdownDlg()
    {
        if (g_sistersShowdownDlgCount == 0)
            return 0;
        std::lock_guard<std::mutex> lock(g_sistersShowdownBagMutex);
        const int count = static_cast<int>(g_sistersShowdownDlgCount);
        if (g_sistersShowdownBagPos == 0 || g_sistersShowdownBagPos >= g_sistersShowdownDlgCount)
        {
            for (int i = 0; i < count; ++i)
                g_sistersShowdownBag[static_cast<std::size_t>(i)] = i;
            for (int i = count - 1; i > 0; --i)
            {
                const int j = static_cast<int>(NextSistersShowdownRand() % static_cast<std::uint32_t>(i + 1));
                std::swap(g_sistersShowdownBag[static_cast<std::size_t>(i)], g_sistersShowdownBag[static_cast<std::size_t>(j)]);
            }
            const int prev = g_sistersShowdownLastIdx.load(std::memory_order_relaxed);
            if (count > 1 && g_sistersShowdownBag[0] == prev)
            {
                const int swapIdx = 1 + static_cast<int>(NextSistersShowdownRand() % static_cast<std::uint32_t>(count - 1));
                std::swap(g_sistersShowdownBag[0], g_sistersShowdownBag[static_cast<std::size_t>(swapIdx)]);
            }
            g_sistersShowdownBagPos = 0;
        }
        const int idx = g_sistersShowdownBag[g_sistersShowdownBagPos++];
        g_sistersShowdownLastIdx.store(idx, std::memory_order_relaxed);
        return g_sistersShowdownDlgPool[static_cast<std::size_t>(idx)];
    }

    std::uint32_t NextBalrogShowdownRand()
    {
        std::uint32_t x = g_balrogShowdownRngState.load(std::memory_order_relaxed) ^ static_cast<std::uint32_t>(GetTickCount64());
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        if (x == 0)
            x = 0xD6E8FEB8u;
        g_balrogShowdownRngState.store(x, std::memory_order_relaxed);
        return x;
    }

    Address PickRandomBalrogShowdownDlg()
    {
        if (g_balrogShowdownDlgCount == 0)
            return 0;
        std::lock_guard<std::mutex> lock(g_balrogShowdownBagMutex);
        const int count = static_cast<int>(g_balrogShowdownDlgCount);
        if (g_balrogShowdownBagPos == 0 || g_balrogShowdownBagPos >= g_balrogShowdownDlgCount)
        {
            for (int i = 0; i < count; ++i)
                g_balrogShowdownBag[static_cast<std::size_t>(i)] = i;
            for (int i = count - 1; i > 0; --i)
            {
                const int j = static_cast<int>(NextBalrogShowdownRand() % static_cast<std::uint32_t>(i + 1));
                std::swap(g_balrogShowdownBag[static_cast<std::size_t>(i)], g_balrogShowdownBag[static_cast<std::size_t>(j)]);
            }
            const int prev = g_balrogShowdownLastIdx.load(std::memory_order_relaxed);
            if (count > 1 && g_balrogShowdownBag[0] == prev)
            {
                const int swapIdx = 1 + static_cast<int>(NextBalrogShowdownRand() % static_cast<std::uint32_t>(count - 1));
                std::swap(g_balrogShowdownBag[0], g_balrogShowdownBag[static_cast<std::size_t>(swapIdx)]);
            }
            g_balrogShowdownBagPos = 0;
        }
        const int idx = g_balrogShowdownBag[g_balrogShowdownBagPos++];
        g_balrogShowdownLastIdx.store(idx, std::memory_order_relaxed);
        return g_balrogShowdownDlgPool[static_cast<std::size_t>(idx)];
    }

    std::uint32_t NextSauronShowdownRand()
    {
        std::uint32_t x = g_sauronShowdownRngState.load(std::memory_order_relaxed) ^ static_cast<std::uint32_t>(GetTickCount64());
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        if (x == 0)
            x = 0x2545F491u;
        g_sauronShowdownRngState.store(x, std::memory_order_relaxed);
        return x;
    }

    Address PickRandomSauronShowdownDlg()
    {
        if (g_sauronShowdownDlgCount == 0)
            return 0;
        std::lock_guard<std::mutex> lock(g_sauronShowdownBagMutex);
        const int count = static_cast<int>(g_sauronShowdownDlgCount);
        if (g_sauronShowdownBagPos == 0 || g_sauronShowdownBagPos >= g_sauronShowdownDlgCount)
        {
            for (int i = 0; i < count; ++i)
                g_sauronShowdownBag[static_cast<std::size_t>(i)] = i;
            for (int i = count - 1; i > 0; --i)
            {
                const int j = static_cast<int>(NextSauronShowdownRand() % static_cast<std::uint32_t>(i + 1));
                std::swap(g_sauronShowdownBag[static_cast<std::size_t>(i)], g_sauronShowdownBag[static_cast<std::size_t>(j)]);
            }
            const int prev = g_sauronShowdownLastIdx.load(std::memory_order_relaxed);
            if (count > 1 && g_sauronShowdownBag[0] == prev)
            {
                const int swapIdx = 1 + static_cast<int>(NextSauronShowdownRand() % static_cast<std::uint32_t>(count - 1));
                std::swap(g_sauronShowdownBag[0], g_sauronShowdownBag[static_cast<std::size_t>(swapIdx)]);
            }
            g_sauronShowdownBagPos = 0;
        }
        const int idx = g_sauronShowdownBag[g_sauronShowdownBagPos++];
        g_sauronShowdownLastIdx.store(idx, std::memory_order_relaxed);
        return g_sauronShowdownDlgPool[static_cast<std::size_t>(idx)];
    }

    std::uint32_t NextAnnatarShowdownRand()
    {
        std::uint32_t x = g_annatarShowdownRngState.load(std::memory_order_relaxed) ^ static_cast<std::uint32_t>(GetTickCount64());
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        if (x == 0)
            x = 0x85A308D3u;
        g_annatarShowdownRngState.store(x, std::memory_order_relaxed);
        return x;
    }

    Address PickRandomAnnatarShowdownDlg()
    {
        if (g_annatarShowdownDlgCount == 0)
            return 0;
        std::lock_guard<std::mutex> lock(g_annatarShowdownBagMutex);
        const int count = static_cast<int>(g_annatarShowdownDlgCount);
        if (g_annatarShowdownBagPos == 0 || g_annatarShowdownBagPos >= g_annatarShowdownDlgCount)
        {
            for (int i = 0; i < count; ++i)
                g_annatarShowdownBag[static_cast<std::size_t>(i)] = i;
            for (int i = count - 1; i > 0; --i)
            {
                const int j = static_cast<int>(NextAnnatarShowdownRand() % static_cast<std::uint32_t>(i + 1));
                std::swap(g_annatarShowdownBag[static_cast<std::size_t>(i)], g_annatarShowdownBag[static_cast<std::size_t>(j)]);
            }
            const int prev = g_annatarShowdownLastIdx.load(std::memory_order_relaxed);
            if (count > 1 && g_annatarShowdownBag[0] == prev)
            {
                const int swapIdx = 1 + static_cast<int>(NextAnnatarShowdownRand() % static_cast<std::uint32_t>(count - 1));
                std::swap(g_annatarShowdownBag[0], g_annatarShowdownBag[static_cast<std::size_t>(swapIdx)]);
            }
            g_annatarShowdownBagPos = 0;
        }
        const int idx = g_annatarShowdownBag[g_annatarShowdownBagPos++];
        g_annatarShowdownLastIdx.store(idx, std::memory_order_relaxed);
        return g_annatarShowdownDlgPool[static_cast<std::size_t>(idx)];
    }

    std::uint32_t NextBaranorShowdownRand()
    {
        std::uint32_t x = g_baranorShowdownRngState.load(std::memory_order_relaxed) ^ static_cast<std::uint32_t>(GetTickCount64());
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        if (x == 0)
            x = 0xBB67AE85u;
        g_baranorShowdownRngState.store(x, std::memory_order_relaxed);
        return x;
    }

    Address PickRandomBaranorShowdownDlg()
    {
        if (g_baranorShowdownDlgCount == 0)
            return 0;
        std::lock_guard<std::mutex> lock(g_baranorShowdownBagMutex);
        const int count = static_cast<int>(g_baranorShowdownDlgCount);
        if (g_baranorShowdownBagPos == 0 || g_baranorShowdownBagPos >= g_baranorShowdownDlgCount)
        {
            for (int i = 0; i < count; ++i)
                g_baranorShowdownBag[static_cast<std::size_t>(i)] = i;
            for (int i = count - 1; i > 0; --i)
            {
                const int j = static_cast<int>(NextBaranorShowdownRand() % static_cast<std::uint32_t>(i + 1));
                std::swap(g_baranorShowdownBag[static_cast<std::size_t>(i)], g_baranorShowdownBag[static_cast<std::size_t>(j)]);
            }
            const int prev = g_baranorShowdownLastIdx.load(std::memory_order_relaxed);
            if (count > 1 && g_baranorShowdownBag[0] == prev)
            {
                const int swapIdx = 1 + static_cast<int>(NextBaranorShowdownRand() % static_cast<std::uint32_t>(count - 1));
                std::swap(g_baranorShowdownBag[0], g_baranorShowdownBag[static_cast<std::size_t>(swapIdx)]);
            }
            g_baranorShowdownBagPos = 0;
        }
        const int idx = g_baranorShowdownBag[g_baranorShowdownBagPos++];
        g_baranorShowdownLastIdx.store(idx, std::memory_order_relaxed);
        return g_baranorShowdownDlgPool[static_cast<std::size_t>(idx)];
    }

    void* FindDialogEntryInMgrSafe(void* mgr, Address targetDlgRec)
    {
        if (!mgr || !targetDlgRec)
            return nullptr;
        __try
        {
            const Address baseMgr = reinterpret_cast<Address>(mgr);
            Address arrPtr = 0;
            std::uint32_t count = 0;
            if (!TryReadPtrSafe(baseMgr + 0xA4E28, arrPtr) || !arrPtr)
                return nullptr;
            if (!TryReadDirectSafe(baseMgr + 0xA4E30, count) || count == 0 || count > 200000u)
                return nullptr;
            for (std::uint32_t i = 0; i < count; ++i)
            {
                const Address slot = arrPtr + static_cast<Address>(i) * 0xE8ULL;
                Address key = 0;
                if (TryReadDirectSafe(slot, key) && key == targetDlgRec)
                    return reinterpret_cast<void*>(slot + 8ULL);
            }
            return nullptr;
        }
        __except (EXCEPTION_EXECUTE_HANDLER) { return nullptr; }
    }

    void __fastcall Hooked_DispatchAudioKeyEntity(void* audioHookSys, void* keyRec, void* srcEntity, void* tgtEntity)
    {
        if (ShouldMuteBossEntityAudio("0x2CE234", keyRec, srcEntity))
            return;
        if (g_origDispatchAudioKeyEnt)
            g_origDispatchAudioKeyEnt(audioHookSys, keyRec, srcEntity, tgtEntity);
    }

    void __fastcall Hooked_DispatchAudioKeyEvt9(void* audioHookSys, void* keyRec, void* srcEntity, void* tgtEntity)
    {
        if (ShouldMuteBossEntityAudio("0x790BD0", keyRec, srcEntity))
            return;
        if (g_origDispatchAudioKeyEvt9)
            g_origDispatchAudioKeyEvt9(audioHookSys, keyRec, srcEntity, tgtEntity);
    }

    void __fastcall Hooked_DispatchAudioKeyLua(void* audioHookSys, void* keyRec, void* srcEntity, void* tgtEntity)
    {
        if (ShouldMuteBossEntityAudio("0x7B096C", keyRec, srcEntity))
            return;
        if (g_origDispatchAudioKeyLua)
            g_origDispatchAudioKeyLua(audioHookSys, keyRec, srcEntity, tgtEntity);
    }

    int MatchBossDlgEvent(Address recPtr)
    {
        if (!recPtr || g_bossDlgEvents.empty())
            return -1;
        auto it = std::lower_bound(
            g_bossDlgEvents.begin(), g_bossDlgEvents.end(), recPtr,
            [](const std::pair<Address, std::int8_t>& p, Address val) { return p.first < val; });
        if (it != g_bossDlgEvents.end() && it->first == recPtr)
            return static_cast<int>(it->second);
        return -1;
    }

    bool IsBossIdxMuted(int bossIdx, bool muteAll)
    {
        if (bossIdx < 0 || bossIdx >= 11)
            return false;
        return muteAll || g_bossVoiceMuted[bossIdx].load(std::memory_order_relaxed);
    }

    __declspec(noinline) bool TryInspectDialogEntrySafe(void* dialogEntry, Address& outRecMinus8, Address& outField0)
    {
        outRecMinus8 = 0;
        outField0 = 0;
        if (!dialogEntry)
            return false;
        __try
        {
            const Address basePtr = reinterpret_cast<Address>(dialogEntry);
            if (FastPtrOk(reinterpret_cast<const void*>(basePtr - 8)))
                outRecMinus8 = *reinterpret_cast<const Address*>(basePtr - 8);
            if (FastPtrOk(reinterpret_cast<const void*>(basePtr)))
                outField0 = *reinterpret_cast<const Address*>(basePtr);
            return true;
        }
        __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
    }

    __declspec(noinline) bool TryReadPtrSafe(void* ptr, Address& outVal)
    {
        outVal = 0;
        if (!ptr)
            return false;
        __try
        {
            if (FastPtrOk(ptr))
            {
                outVal = *reinterpret_cast<const Address*>(ptr);
                return true;
            }
            return false;
        }
        __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
    }

    // v0.9.5: Primary Dialog.Event runtime gate (0x54E700, 3 callers: 0xD1FF82, 0xD21159, 0xD2154F).
    // Returns nullptr to cancel voice + subtitle cleanly.
    // v0.10.4: Respects F8 Mute normally (no bypass), then in Campaign ALWAYS swaps
    //          dx_Sh03_060b_010_WitchKing [0x8EB0118D] to 1 of 9 curated WK PT-BR lines.
    void* __fastcall Hooked_EvalDialogEvent(void* mgr, void* dialogEntry, void* speakerCtx, std::uint32_t lastTimeOrId, std::uint8_t flag)
    {
        if (g_anyBossVoiceMuted.load(std::memory_order_relaxed))
        {
            const bool muteAll = g_muteAllBossVoices.load(std::memory_order_relaxed);
            Address recMinus8 = 0, field0 = 0;
            TryInspectDialogEntrySafe(dialogEntry, recMinus8, field0);
            const Address spkAddr = reinterpret_cast<Address>(speakerCtx);
            const int entBoss = spkAddr ? GetFastBossIdxByEntity(spkAddr) : -1;
            const int dlgBossM8 = MatchBossDlgEvent(recMinus8);
            const int dlgBossF0 = MatchBossDlgEvent(field0);
            const int matchedBoss = (entBoss >= 0)
                ? (IsBossIdxMuted(entBoss, muteAll) ? entBoss : -1)
                : ((dlgBossM8 >= 0 && IsBossIdxMuted(dlgBossM8, muteAll)) ? dlgBossM8
                    : ((dlgBossF0 >= 0 && IsBossIdxMuted(dlgBossF0, muteAll)) ? dlgBossF0 : -1));
            if (matchedBoss >= 0)
            {
                g_voMuteBlockedCount.fetch_add(1u, std::memory_order_relaxed);
                if (g_voDlgBlkLogs.load(std::memory_order_relaxed) < 15)
                {
                    const int n = g_voDlgBlkLogs.fetch_add(1, std::memory_order_relaxed);
                    if (n < 15)
                    {
                        const Address hitRec = (dlgBossM8 >= 0) ? recMinus8 : ((dlgBossF0 >= 0) ? field0 : (recMinus8 ? recMinus8 : field0));
                        CF_LOG_VERBOSE(
                            "Captain Forms: [VO-DLG-BLK] via=0x54E700 boss=%d ent=0x%llx recM8=0x%llx (%s) f0=0x%llx r9=%u flag=%u muteAll=%d",
                            matchedBoss,
                            static_cast<unsigned long long>(spkAddr),
                            static_cast<unsigned long long>(recMinus8),
                            hitRec ? ReadRecordName(hitRec).c_str() : "null",
                            static_cast<unsigned long long>(field0),
                            lastTimeOrId,
                            static_cast<unsigned>(flag),
                            muteAll ? 1 : 0);
                    }
                }
                return nullptr;
            }
            if (g_voDlgObsLogs.load(std::memory_order_relaxed) < 15)
            {
                const int n = g_voDlgObsLogs.fetch_add(1, std::memory_order_relaxed);
                if (n < 15)
                {
                    CF_LOG_VERBOSE(
                        "Captain Forms: [VO-DLG-OBS] via=0x54E700 rdx=0x%llx recM8=0x%llx (%s) f0=0x%llx (%s) r8=0x%llx r9=%u flag=%u",
                        static_cast<unsigned long long>(reinterpret_cast<Address>(dialogEntry)),
                        static_cast<unsigned long long>(recMinus8),
                        recMinus8 ? ReadRecordName(recMinus8).c_str() : "null",
                        static_cast<unsigned long long>(field0),
                        field0 ? ReadRecordName(field0).c_str() : "null",
                        static_cast<unsigned long long>(spkAddr),
                        lastTimeOrId,
                        static_cast<unsigned>(flag));
                }
            }
        }
        if (g_dlgWkShowdownTrigger && g_wkShowdownDlgCount > 0 && !IsWkShowdownBlockedBySiegeOrThrone())
        {
            Address recM8 = 0, f0 = 0;
            TryInspectDialogEntrySafe(dialogEntry, recM8, f0);
            if (recM8 == g_dlgWkShowdownTrigger || f0 == g_dlgWkShowdownTrigger)
            {
                const Address chosen = PickRandomWkShowdownDlg();
                if (chosen)
                {
                    g_lastBaranorShowdownMs.store(GetTickCount64(), std::memory_order_release);
                    void* swappedEntry = FindDialogEntryInMgrSafe(mgr, chosen);
                    void* useEntry = swappedEntry ? swappedEntry : dialogEntry;
                    const bool didSwap = (swappedEntry != nullptr && swappedEntry != dialogEntry);
                    CF_LOG_VERBOSE(
                        "Captain Forms: [WK-SHWDN] dlg=%s swapped=%d",
                        ReadRecordName(chosen).c_str(),
                        didSwap ? 1 : 0);
                    return g_origEvalDialogEvent ? g_origEvalDialogEvent(mgr, useEntry, speakerCtx, lastTimeOrId, flag) : nullptr;
                }
            }
        }
        if (g_dlgIsildurShowdownTrigger && g_isildurShowdownDlgCount > 0 && !IsWkShowdownBlockedBySiegeOrThrone())
        {
            Address recM8 = 0, f0 = 0;
            TryInspectDialogEntrySafe(dialogEntry, recM8, f0);
            if (recM8 == g_dlgIsildurShowdownTrigger || f0 == g_dlgIsildurShowdownTrigger)
            {
                const Address chosen = PickRandomIsildurShowdownDlg();
                if (chosen)
                {
                    g_lastBaranorShowdownMs.store(GetTickCount64(), std::memory_order_release);
                    void* swappedEntry = FindDialogEntryInMgrSafe(mgr, chosen);
                    void* useEntry = swappedEntry ? swappedEntry : dialogEntry;
                    const bool didSwap = (swappedEntry != nullptr && swappedEntry != dialogEntry);
                    CF_LOG_VERBOSE(
                        "Captain Forms: [ISILDUR-SHWDN] dlg=%s swapped=%d",
                        ReadRecordName(chosen).c_str(),
                        didSwap ? 1 : 0);
                    return g_origEvalDialogEvent ? g_origEvalDialogEvent(mgr, useEntry, speakerCtx, lastTimeOrId, flag) : nullptr;
                }
            }
        }
        if (g_dlgSuladanShowdownTrigger && g_suladanShowdownDlgCount > 0 && !IsWkShowdownBlockedBySiegeOrThrone())
        {
            Address recM8 = 0, f0 = 0;
            TryInspectDialogEntrySafe(dialogEntry, recM8, f0);
            if (recM8 == g_dlgSuladanShowdownTrigger || f0 == g_dlgSuladanShowdownTrigger)
            {
                const Address chosen = PickRandomSuladanShowdownDlg();
                if (chosen)
                {
                    g_lastBaranorShowdownMs.store(GetTickCount64(), std::memory_order_release);
                    void* swappedEntry = FindDialogEntryInMgrSafe(mgr, chosen);
                    void* useEntry = swappedEntry ? swappedEntry : dialogEntry;
                    const bool didSwap = (swappedEntry != nullptr && swappedEntry != dialogEntry);
                    CF_LOG_VERBOSE(
                        "Captain Forms: [SULADAN-SHWDN] dlg=%s swapped=%d",
                        ReadRecordName(chosen).c_str(),
                        didSwap ? 1 : 0);
                    return g_origEvalDialogEvent ? g_origEvalDialogEvent(mgr, useEntry, speakerCtx, lastTimeOrId, flag) : nullptr;
                }
            }
        }
        if (g_dlgHelmShowdownTrigger && g_helmShowdownDlgCount > 0 && !IsWkShowdownBlockedBySiegeOrThrone())
        {
            Address recM8 = 0, f0 = 0;
            TryInspectDialogEntrySafe(dialogEntry, recM8, f0);
            if (recM8 == g_dlgHelmShowdownTrigger || f0 == g_dlgHelmShowdownTrigger)
            {
                const Address chosen = PickRandomHelmShowdownDlg();
                if (chosen)
                {
                    g_lastBaranorShowdownMs.store(GetTickCount64(), std::memory_order_release);
                    void* swappedEntry = FindDialogEntryInMgrSafe(mgr, chosen);
                    void* useEntry = swappedEntry ? swappedEntry : dialogEntry;
                    const bool didSwap = (swappedEntry != nullptr && swappedEntry != dialogEntry);
                    CF_LOG_VERBOSE(
                        "Captain Forms: [HELM-SHWDN] dlg=%s swapped=%d",
                        ReadRecordName(chosen).c_str(),
                        didSwap ? 1 : 0);
                    return g_origEvalDialogEvent ? g_origEvalDialogEvent(mgr, useEntry, speakerCtx, lastTimeOrId, flag) : nullptr;
                }
            }
        }
        if (g_dlgSistersShowdownTrigger && g_sistersShowdownDlgCount > 0 && !IsWkShowdownBlockedBySiegeOrThrone())
        {
            Address recM8 = 0, f0 = 0;
            TryInspectDialogEntrySafe(dialogEntry, recM8, f0);
            if (recM8 == g_dlgSistersShowdownTrigger || f0 == g_dlgSistersShowdownTrigger)
            {
                const Address chosen = PickRandomSistersShowdownDlg();
                if (chosen)
                {
                    g_lastBaranorShowdownMs.store(GetTickCount64(), std::memory_order_release);
                    void* swappedEntry = FindDialogEntryInMgrSafe(mgr, chosen);
                    void* useEntry = swappedEntry ? swappedEntry : dialogEntry;
                    const bool didSwap = (swappedEntry != nullptr && swappedEntry != dialogEntry);
                    CF_LOG_VERBOSE(
                        "Captain Forms: [SISTERS-SHWDN] dlg=%s swapped=%d",
                        ReadRecordName(chosen).c_str(),
                        didSwap ? 1 : 0);
                    return g_origEvalDialogEvent ? g_origEvalDialogEvent(mgr, useEntry, speakerCtx, lastTimeOrId, flag) : nullptr;
                }
            }
        }
        if (g_dlgBalrogShowdownTrigger && g_balrogShowdownDlgCount > 0 && !IsWkShowdownBlockedBySiegeOrThrone())
        {
            Address recM8 = 0, f0 = 0;
            TryInspectDialogEntrySafe(dialogEntry, recM8, f0);
            if (recM8 == g_dlgBalrogShowdownTrigger || f0 == g_dlgBalrogShowdownTrigger)
            {
                const Address chosen = PickRandomBalrogShowdownDlg();
                if (chosen)
                {
                    g_lastBaranorShowdownMs.store(GetTickCount64(), std::memory_order_release);
                    void* swappedEntry = FindDialogEntryInMgrSafe(mgr, chosen);
                    void* useEntry = swappedEntry ? swappedEntry : dialogEntry;
                    const bool didSwap = (swappedEntry != nullptr && swappedEntry != dialogEntry);
                    CF_LOG_VERBOSE(
                        "Captain Forms: [BALROG-SHWDN] dlg=%s swapped=%d",
                        ReadRecordName(chosen).c_str(),
                        didSwap ? 1 : 0);
                    return g_origEvalDialogEvent ? g_origEvalDialogEvent(mgr, useEntry, speakerCtx, lastTimeOrId, flag) : nullptr;
                }
            }
        }
        if (g_dlgSauronShowdownTrigger && g_sauronShowdownDlgCount > 0 && !IsWkShowdownBlockedBySiegeOrThrone())
        {
            Address recM8 = 0, f0 = 0;
            TryInspectDialogEntrySafe(dialogEntry, recM8, f0);
            if (recM8 == g_dlgSauronShowdownTrigger || f0 == g_dlgSauronShowdownTrigger)
            {
                const Address chosen = PickRandomSauronShowdownDlg();
                if (chosen)
                {
                    g_lastBaranorShowdownMs.store(GetTickCount64(), std::memory_order_release);
                    void* swappedEntry = FindDialogEntryInMgrSafe(mgr, chosen);
                    void* useEntry = swappedEntry ? swappedEntry : dialogEntry;
                    const bool didSwap = (swappedEntry != nullptr && swappedEntry != dialogEntry);
                    CF_LOG_VERBOSE(
                        "Captain Forms: [SAURON-SHWDN] dlg=%s swapped=%d",
                        ReadRecordName(chosen).c_str(),
                        didSwap ? 1 : 0);
                    return g_origEvalDialogEvent ? g_origEvalDialogEvent(mgr, useEntry, speakerCtx, lastTimeOrId, flag) : nullptr;
                }
            }
        }
        if (g_dlgAnnatarShowdownTrigger && g_annatarShowdownDlgCount > 0 && !IsWkShowdownBlockedBySiegeOrThrone())
        {
            Address recM8 = 0, f0 = 0;
            TryInspectDialogEntrySafe(dialogEntry, recM8, f0);
            if (recM8 == g_dlgAnnatarShowdownTrigger || f0 == g_dlgAnnatarShowdownTrigger)
            {
                const Address chosen = PickRandomAnnatarShowdownDlg();
                if (chosen)
                {
                    g_lastBaranorShowdownMs.store(GetTickCount64(), std::memory_order_release);
                    void* swappedEntry = FindDialogEntryInMgrSafe(mgr, chosen);
                    void* useEntry = swappedEntry ? swappedEntry : dialogEntry;
                    const bool didSwap = (swappedEntry != nullptr && swappedEntry != dialogEntry);
                    CF_LOG_VERBOSE(
                        "Captain Forms: [ANNATAR-SHWDN] dlg=%s swapped=%d",
                        ReadRecordName(chosen).c_str(),
                        didSwap ? 1 : 0);
                    return g_origEvalDialogEvent ? g_origEvalDialogEvent(mgr, useEntry, speakerCtx, lastTimeOrId, flag) : nullptr;
                }
            }
        }
        if (g_dlgBaranorShowdownTrigger && g_baranorShowdownDlgCount > 0 && !IsWkShowdownBlockedBySiegeOrThrone())
        {
            Address recM8 = 0, f0 = 0;
            TryInspectDialogEntrySafe(dialogEntry, recM8, f0);
            if (recM8 == g_dlgBaranorShowdownTrigger || f0 == g_dlgBaranorShowdownTrigger)
            {
                const Address chosen = PickRandomBaranorShowdownDlg();
                if (chosen)
                {
                    g_lastBaranorShowdownMs.store(GetTickCount64(), std::memory_order_release);
                    void* swappedEntry = FindDialogEntryInMgrSafe(mgr, chosen);
                    void* useEntry = swappedEntry ? swappedEntry : dialogEntry;
                    const bool didSwap = (swappedEntry != nullptr && swappedEntry != dialogEntry);
                    CF_LOG_VERBOSE(
                        "Captain Forms: [BARANOR-SHWDN] dlg=%s swapped=%d",
                        ReadRecordName(chosen).c_str(),
                        didSwap ? 1 : 0);
                    return g_origEvalDialogEvent ? g_origEvalDialogEvent(mgr, useEntry, speakerCtx, lastTimeOrId, flag) : nullptr;
                }
            }
        }
        if (g_dlgIdrilShowdownTrigger && !IsWkShowdownBlockedBySiegeOrThrone())
        {
            Address recM8 = 0, f0 = 0;
            TryInspectDialogEntrySafe(dialogEntry, recM8, f0);
            if (recM8 == g_dlgIdrilShowdownTrigger || f0 == g_dlgIdrilShowdownTrigger)
            {
                g_lastIdrilShowdownMs.store(GetTickCount64(), std::memory_order_release);
                CF_LOG_VERBOSE(
                    "Captain Forms: [IDRIL-SHWDN] dlg=%s swapped=0",
                    ReadRecordName(g_dlgIdrilShowdownTrigger).c_str());
                return g_origEvalDialogEvent ? g_origEvalDialogEvent(mgr, dialogEntry, speakerCtx, lastTimeOrId, flag) : nullptr;
            }
        }
        if (g_dlgCastamirShowdownTrigger && !IsWkShowdownBlockedBySiegeOrThrone())
        {
            Address recM8 = 0, f0 = 0;
            TryInspectDialogEntrySafe(dialogEntry, recM8, f0);
            if (recM8 == g_dlgCastamirShowdownTrigger || f0 == g_dlgCastamirShowdownTrigger)
            {
                g_lastCastamirShowdownMs.store(GetTickCount64(), std::memory_order_release);
                g_castamirPitIntroOneShotPending.store(true, std::memory_order_release);
                CF_LOG_VERBOSE(
                    "Captain Forms: [CASTAMIR-SHWDN] dlg=%s oneShot=1",
                    ReadRecordName(g_dlgCastamirShowdownTrigger).c_str());
                return g_origEvalDialogEvent ? g_origEvalDialogEvent(mgr, dialogEntry, speakerCtx, lastTimeOrId, flag) : nullptr;
            }
        }
        return g_origEvalDialogEvent ? g_origEvalDialogEvent(mgr, dialogEntry, speakerCtx, lastTimeOrId, flag) : nullptr;
    }

    // v0.9.5: Cooldown/suppression check (0x54EAD0, 2 callers: 0x54E742 inside 0x54E700 + 0xD2502F -> 0x54D7E0).
    // Returns true to suppress both paths cleanly.
    bool __fastcall Hooked_IsDialogSuppressed(void* mgrOrCooldown, void* dialogRecOrData, void* speakerCtx, std::uint32_t lastTimeOrId)
    {
        if (g_anyBossVoiceMuted.load(std::memory_order_relaxed))
        {
            const bool muteAll = g_muteAllBossVoices.load(std::memory_order_relaxed);
            const Address rdxAddr = reinterpret_cast<Address>(dialogRecOrData);
            Address rdxDeref = 0;
            TryReadPtrSafe(dialogRecOrData, rdxDeref);
            const Address spkAddr = reinterpret_cast<Address>(speakerCtx);
            const int entBoss = spkAddr ? GetFastBossIdxByEntity(spkAddr) : -1;
            const int dlgBoss = MatchBossDlgEvent(rdxAddr);
            const int dlgBossD = MatchBossDlgEvent(rdxDeref);
            const int matchedBoss = (entBoss >= 0)
                ? (IsBossIdxMuted(entBoss, muteAll) ? entBoss : -1)
                : ((dlgBoss >= 0 && IsBossIdxMuted(dlgBoss, muteAll)) ? dlgBoss
                    : ((dlgBossD >= 0 && IsBossIdxMuted(dlgBossD, muteAll)) ? dlgBossD : -1));
            if (matchedBoss >= 0)
            {
                g_voMuteBlockedCount.fetch_add(1u, std::memory_order_relaxed);
                if (g_voDlgBlkLogs.load(std::memory_order_relaxed) < 15)
                {
                    const int n = g_voDlgBlkLogs.fetch_add(1, std::memory_order_relaxed);
                    if (n < 15)
                    {
                        const Address hitRec = (dlgBoss >= 0) ? rdxAddr : ((dlgBossD >= 0) ? rdxDeref : rdxAddr);
                        CF_LOG_VERBOSE(
                            "Captain Forms: [VO-DLG-BLK] via=0x54EAD0 boss=%d ent=0x%llx rdx=0x%llx (%s) deref=0x%llx r9=%u muteAll=%d",
                            matchedBoss,
                            static_cast<unsigned long long>(spkAddr),
                            static_cast<unsigned long long>(rdxAddr),
                            hitRec ? ReadRecordName(hitRec).c_str() : "null",
                            static_cast<unsigned long long>(rdxDeref),
                            lastTimeOrId,
                            muteAll ? 1 : 0);
                    }
                }
                return true;
            }
        }
        return g_origIsDialogSuppressed ? g_origIsDialogSuppressed(mgrOrCooldown, dialogRecOrData, speakerCtx, lastTimeOrId) : false;
    }

    // v0.11.1-dev: Lightweight C++ string override for Sauron (War Form) ONLY.
    // Reimplements the 4-instruction 0x471EF4 tail directly (no RIP-rel trampoline copy!) and returns UTF-16LE wchar_t*.
    const wchar_t* __fastcall Hooked_LookupLocalizedString(std::uint32_t strHash)
    {
        const Address base = g_gameBase.load(std::memory_order_relaxed);
        void* locMgr = base ? *reinterpret_cast<void* const*>(base + Rva::GlobalLocMgrPtr) : nullptr;
        using GetStrVtblFn = const wchar_t*(__fastcall*)(void*, std::uint32_t, std::uint32_t);
        if (strHash == kHashAppNameSauron || strHash == kHashAppNameSauronWarForm)
        {
            std::int8_t lang = g_locIsPtBr.load(std::memory_order_relaxed);
            if (lang < 0 && locMgr)
            {
                void* const* vtbl = *reinterpret_cast<void* const* const*>(locMgr);
                const wchar_t* wk = reinterpret_cast<GetStrVtblFn>(vtbl[0x48 / 8])(locMgr, kHashAppNameWitchKing, 0);
                lang = (wk && std::wcsstr(wk, L"Bruxo") != nullptr) ? 1 : 0;
                g_locIsPtBr.store(lang, std::memory_order_relaxed);
            }
            return (lang == 0) ? L"Sauron, War Form" : L"Sauron, Forma de Guerra";
        }
        if (strHash == kHashAppNameAnnatar)
        {
            std::int8_t lang = g_locIsPtBr.load(std::memory_order_relaxed);
            if (lang < 0 && locMgr)
            {
                void* const* vtbl = *reinterpret_cast<void* const* const*>(locMgr);
                const wchar_t* wk = reinterpret_cast<GetStrVtblFn>(vtbl[0x48 / 8])(locMgr, kHashAppNameWitchKing, 0);
                lang = (wk && std::wcsstr(wk, L"Bruxo") != nullptr) ? 1 : 0;
                g_locIsPtBr.store(lang, std::memory_order_relaxed);
            }
            return (lang == 0) ? L"Annatar, Lord of Gifts" : L"Annatar, o Senhor dos Presentes";
        }
        if (strHash == kHashAppNameCastamir)
            return L"General Castamir";
        if (!locMgr)
            return reinterpret_cast<const wchar_t*>(base + Rva::LocFallbackEmptyW);
        void* const* vtbl = *reinterpret_cast<void* const* const*>(locMgr);
        return reinterpret_cast<GetStrVtblFn>(vtbl[0x48 / 8])(locMgr, strHash, 0);
    }

    void InstallRuntimeHooks()
    {
        const std::uint8_t kIsBundlePrefix[10] = { 0x48, 0x83, 0xEC, 0x28, 0x4C, 0x8B, 0xC2, 0x4C, 0x8B, 0xC9 };
        const std::uint8_t kSpawnGatePrefix[15] = { 0x48, 0x89, 0x5C, 0x24, 0x08, 0x48, 0x89, 0x6C, 0x24, 0x10, 0x48, 0x89, 0x74, 0x24, 0x18 };
        const std::uint8_t kSpawnGateInnerPrefix[15] = { 0x48, 0x89, 0x5C, 0x24, 0x08, 0x48, 0x89, 0x6C, 0x24, 0x10, 0x48, 0x89, 0x74, 0x24, 0x18 };
        const std::uint8_t kSpawnerAssaultPrefix[10] = { 0x48, 0x89, 0x5C, 0x24, 0x08, 0x57, 0x48, 0x83, 0xEC, 0x20 };
        const std::uint8_t kQueueFmExecPrefix[13] = { 0x48, 0x89, 0x5C, 0x24, 0x08, 0x57, 0x48, 0x83, 0xEC, 0x50, 0x48, 0x8B, 0xD9 };
        const std::uint8_t kQueueFmPrefix[15] = { 0x48, 0x89, 0x5C, 0x24, 0x08, 0x48, 0x89, 0x6C, 0x24, 0x10, 0x48, 0x89, 0x74, 0x24, 0x18 };
        const std::uint8_t kSummonActionPrefix[10] = { 0x4C, 0x89, 0x44, 0x24, 0x18, 0x48, 0x89, 0x54, 0x24, 0x10 };
        const std::uint8_t kSpawnCharFmPrefix[15] = { 0x48, 0x8B, 0xC4, 0x48, 0x89, 0x58, 0x08, 0x4C, 0x89, 0x48, 0x20, 0x4C, 0x89, 0x40, 0x18 };
        const std::uint8_t kShouldDmgAlignPrefix[15] = { 0x48, 0x89, 0x5C, 0x24, 0x08, 0x48, 0x89, 0x74, 0x24, 0x10, 0x48, 0x89, 0x7C, 0x24, 0x18 };
        const std::uint8_t kApplyDamagePrefix[15] = { 0x48, 0x8B, 0xC4, 0x48, 0x89, 0x58, 0x08, 0x48, 0x89, 0x68, 0x10, 0x48, 0x89, 0x70, 0x18 };
        const std::uint8_t kPlayerUpdatePrefix[10] = { 0x48, 0x89, 0x5C, 0x24, 0x08, 0x57, 0x48, 0x83, 0xEC, 0x20 };
        const std::uint8_t kPlayerCombatTickPrefix[15] = { 0x48, 0x8B, 0xC4, 0x48, 0x89, 0x58, 0x10, 0x48, 0x89, 0x70, 0x18, 0x48, 0x89, 0x78, 0x20 };
        const std::uint8_t kSetMountCorePrefix[15] = { 0x48, 0x89, 0x5C, 0x24, 0x08, 0x48, 0x89, 0x6C, 0x24, 0x10, 0x48, 0x89, 0x74, 0x24, 0x18 };
        const std::uint8_t kSpawnMountForRiderPrefix[19] = {
            0x48, 0x8B, 0xC4, 0x48, 0x89, 0x58, 0x08, 0x48, 0x89, 0x70, 0x10,
            0x57, 0x48, 0x81, 0xEC, 0xC0, 0x00, 0x00, 0x00
        };
        const std::uint8_t kDispatchAudioKeyPrefix[7] = { 0x48, 0x81, 0xEC, 0xE8, 0x00, 0x00, 0x00 };
        const std::uint8_t kDispatchAudioKeyEntPrefix[6] = { 0x40, 0x53, 0x48, 0x83, 0xEC, 0x20 };
        const std::uint8_t kDispatchAudioKeyEvt9Prefix[10] = { 0x48, 0x89, 0x5C, 0x24, 0x08, 0x48, 0x89, 0x74, 0x24, 0x10 };
        const std::uint8_t kDispatchAudioKeyLuaPrefix[6] = { 0x40, 0x53, 0x48, 0x83, 0xEC, 0x20 };
        const std::uint8_t kEvalDialogEventPrefix[15] = { 0x48, 0x89, 0x5C, 0x24, 0x20, 0x4C, 0x89, 0x44, 0x24, 0x18, 0x48, 0x89, 0x4C, 0x24, 0x08 };
        const std::uint8_t kIsDialogSuppressedPrefix[15] = { 0x48, 0x8B, 0xC4, 0x48, 0x89, 0x58, 0x08, 0x48, 0x89, 0x70, 0x10, 0x48, 0x89, 0x78, 0x20 };
        const std::uint8_t kLookupLocStrPrefix[9] = { 0x8B, 0xD1, 0x48, 0x8B, 0x0D, 0x03, 0x01, 0x29, 0x02 };

        Address tramp1 = 0, tramp2 = 0, tramp3 = 0, tramp4 = 0, tramp5 = 0, tramp7 = 0, tramp8 = 0, tramp9 = 0, tramp10 = 0, tramp11 = 0, tramp14 = 0, tramp15 = 0, tramp16 = 0, tramp17 = 0, tramp18 = 0, tramp19 = 0, tramp20 = 0, tramp21 = 0, tramp22 = 0, tramp23 = 0, tramp24 = 0;
        bool adChained = false;
        const bool ok1 = InstallInlineHook(Rva::IsBundleLoaded, reinterpret_cast<void*>(&Hooked_IsBundleLoaded), 10, kIsBundlePrefix, sizeof(kIsBundlePrefix), g_isBundleLoadedHook, tramp1);
        g_origIsBundleLoaded = reinterpret_cast<IsBundleLoadedFn>(tramp1);

        const bool ok2 = InstallInlineHook(Rva::SpawnGateCharBundleMgr, reinterpret_cast<void*>(&Hooked_SpawnGate), 15, kSpawnGatePrefix, sizeof(kSpawnGatePrefix), g_spawnGateHook, tramp2);
        g_origSpawnGate = reinterpret_cast<SpawnGateFn>(tramp2);

        const bool ok11 = InstallInlineHook(Rva::SpawnGateInner, reinterpret_cast<void*>(&Hooked_SpawnGateInner), 15, kSpawnGateInnerPrefix, sizeof(kSpawnGateInnerPrefix), g_spawnGateInnerHook, tramp11);
        g_origSpawnGateInner = reinterpret_cast<SpawnGateInnerFn>(tramp11);

        const bool ok14 = InstallInlineHook(Rva::SpawnerAssaultOrJob, reinterpret_cast<void*>(&Hooked_SpawnerAssaultOrJob), 10, kSpawnerAssaultPrefix, sizeof(kSpawnerAssaultPrefix), g_spawnerAssaultHook, tramp14);
        g_origSpawnerAssault = reinterpret_cast<SpawnerAssaultFn>(tramp14);

        const bool ok3 = InstallInlineHook(Rva::QueueFmSpawnExecute, reinterpret_cast<void*>(&Hooked_QueueFmSpawnExecute), 13, kQueueFmExecPrefix, sizeof(kQueueFmExecPrefix), g_queueFmSpawnExecHook, tramp3);
        g_origQueueFmSpawnExecute = reinterpret_cast<QueueFmSpawnExecuteFn>(tramp3);

        const bool ok4 = InstallInlineHook(Rva::QueueFmSpawn, reinterpret_cast<void*>(&Hooked_QueueFmSpawn), 15, kQueueFmPrefix, sizeof(kQueueFmPrefix), g_queueFmSpawnHook, tramp4);
        g_origQueueFmSpawn = reinterpret_cast<QueueFmSpawnFn>(tramp4);

        const bool ok5 = InstallInlineHook(Rva::SummonAction, reinterpret_cast<void*>(&Hooked_SummonAction), 10, kSummonActionPrefix, sizeof(kSummonActionPrefix), g_summonActionHook, tramp5);
        g_origSummonAction = reinterpret_cast<SummonActionFn>(tramp5);

        const bool ok7 = InstallInlineHook(Rva::SpawnCharacterFromFM, reinterpret_cast<void*>(&Hooked_SpawnCharacterFromFM), 15, kSpawnCharFmPrefix, sizeof(kSpawnCharFmPrefix), g_spawnCharFmHook, tramp7);
        g_origSpawnCharacterFromFM = reinterpret_cast<SpawnCharacterFromFmFn>(tramp7);

        const bool ok8 = InstallInlineHook(Rva::ShouldDamageByAlignment, reinterpret_cast<void*>(&Hooked_ShouldDamageByAlignment), 15, kShouldDmgAlignPrefix, sizeof(kShouldDmgAlignPrefix), g_shouldDmgAlignHook, tramp8);
        g_origShouldDamageByAlignment = reinterpret_cast<ShouldDamageByAlignmentFn>(tramp8);

        const bool ok9 = InstallInlineHook(Rva::PlayerUpdate, reinterpret_cast<void*>(&Hooked_PlayerUpdate), 10, kPlayerUpdatePrefix, sizeof(kPlayerUpdatePrefix), g_playerUpdateHook, tramp9);
        g_origPlayerUpdate = reinterpret_cast<PlayerUpdateFn>(tramp9);

        const bool ok10 = InstallInlineHook(Rva::PlayerCombatTick, reinterpret_cast<void*>(&Hooked_PlayerCombatTick), 15, kPlayerCombatTickPrefix, sizeof(kPlayerCombatTickPrefix), g_playerCombatTickHook, tramp10);
        g_origPlayerCombatTick = reinterpret_cast<PlayerCombatTickFn>(tramp10);

        const bool ok15 = InstallInlineHook(Rva::SetMountCore, reinterpret_cast<void*>(&Hooked_SetMountCore), 15, kSetMountCorePrefix, sizeof(kSetMountCorePrefix), g_setMountCoreHook, tramp15);
        g_origSetMountCore = reinterpret_cast<SetMountCoreFn>(tramp15);

        const bool ok16 = InstallInlineHook(Rva::SpawnMountForRider, reinterpret_cast<void*>(&Hooked_SpawnMountForRider), 19, kSpawnMountForRiderPrefix, sizeof(kSpawnMountForRiderPrefix), g_spawnMountHook, tramp16);
        g_origSpawnMountForRider = reinterpret_cast<SpawnMountForRiderFn>(tramp16);

        const bool ok17 = InstallInlineHook(Rva::DispatchAudioKey, reinterpret_cast<void*>(&Hooked_DispatchAudioKey), 7, kDispatchAudioKeyPrefix, sizeof(kDispatchAudioKeyPrefix), g_dispatchAudioKeyHook, tramp17);
        g_origDispatchAudioKey = reinterpret_cast<DispatchAudioKeyFn>(tramp17);

        const bool ok18 = InstallInlineHook(Rva::DispatchAudioKeyEntity, reinterpret_cast<void*>(&Hooked_DispatchAudioKeyEntity), 6, kDispatchAudioKeyEntPrefix, sizeof(kDispatchAudioKeyEntPrefix), g_dispatchAudioKeyEntHook, tramp18);
        g_origDispatchAudioKeyEnt = reinterpret_cast<DispatchAudioKeyEntityFn>(tramp18);

        const bool ok19 = InstallInlineHook(Rva::DispatchAudioKeyEvt9, reinterpret_cast<void*>(&Hooked_DispatchAudioKeyEvt9), 10, kDispatchAudioKeyEvt9Prefix, sizeof(kDispatchAudioKeyEvt9Prefix), g_dispatchAudioKeyEvt9Hook, tramp19);
        g_origDispatchAudioKeyEvt9 = reinterpret_cast<DispatchAudioKeyEntityFn>(tramp19);

        const bool ok20 = InstallInlineHook(Rva::DispatchAudioKeyLua, reinterpret_cast<void*>(&Hooked_DispatchAudioKeyLua), 6, kDispatchAudioKeyLuaPrefix, sizeof(kDispatchAudioKeyLuaPrefix), g_dispatchAudioKeyLuaHook, tramp20);
        g_origDispatchAudioKeyLua = reinterpret_cast<DispatchAudioKeyEntityFn>(tramp20);

        const bool ok21 = InstallInlineHook(Rva::EvalDialogEvent, reinterpret_cast<void*>(&Hooked_EvalDialogEvent), 15, kEvalDialogEventPrefix, sizeof(kEvalDialogEventPrefix), g_evalDialogEventHook, tramp21);
        g_origEvalDialogEvent = reinterpret_cast<EvalDialogEventFn>(tramp21);

        const bool ok22 = InstallInlineHook(Rva::IsDialogSuppressed, reinterpret_cast<void*>(&Hooked_IsDialogSuppressed), 15, kIsDialogSuppressedPrefix, sizeof(kIsDialogSuppressedPrefix), g_isDialogSuppressedHook, tramp22);
        g_origIsDialogSuppressed = reinterpret_cast<IsDialogSuppressedFn>(tramp22);

        const bool ok23 = InstallInlineHook(Rva::LookupLocalizedString, reinterpret_cast<void*>(&Hooked_LookupLocalizedString), 9, kLookupLocStrPrefix, sizeof(kLookupLocStrPrefix), g_lookupLocStrHook, tramp23);
        (void)tramp23; // Detour calls LocMgr->vtbl[9] directly (no RIP-rel execution in trampoline!)

        const bool ok24 = InstallInlineHookChainSafe(Rva::ApplyDamageInternal, reinterpret_cast<void*>(&Hooked_ApplyDamageInternal), 15, kApplyDamagePrefix, sizeof(kApplyDamagePrefix), g_applyDamageHook, tramp24, adChained);
        g_origApplyDamageInternal = reinterpret_cast<ApplyDamageInternalFn>(tramp24);

        g_runtimeHooksReady.store(true, std::memory_order_release);
        ModLoader::LogAPI::GetSingleton()->Log(
            "Captain Forms v0.14.20: hooks[1/2] IsB=%d SG=%d GI=%d SJ=%d Ex=%d Q=%d Sum=%d SFM=%d AS=%d PU=%d PT=%d SM=%d SpM=%d AM=%d AE=%d AE9=%d AL=%d ED=%d SD=%d LS=%d AD=%d",
            ok1 ? 1 : 0, ok2 ? 1 : 0, ok11 ? 1 : 0, ok14 ? 1 : 0, ok3 ? 1 : 0, ok4 ? 1 : 0, ok5 ? 1 : 0, ok7 ? 1 : 0, ok8 ? 1 : 0, ok9 ? 1 : 0, ok10 ? 1 : 0, ok15 ? 1 : 0, ok16 ? 1 : 0, ok17 ? 1 : 0, ok18 ? 1 : 0, ok19 ? 1 : 0, ok20 ? 1 : 0, ok21 ? 1 : 0, ok22 ? 1 : 0, ok23 ? 1 : 0, ok24 ? (adChained ? 2 : 1) : 0);
        CF_LOG_VERBOSE(
            "Captain Forms v0.14.20: hooks[2/2] align=%zu bndl=%zu type=%zu vo=%zu dlg=%zu shwdn[WK=%zu IS=%zu SUL=%zu HM=%zu SIS=%zu BG=%zu SRN=%zu ANN=%zu BAR=%zu]",
            g_fastFriendlyAlignCount,
            g_tgRecords.whitelistedBossBundles.size(),
            g_tgRecords.whitelistedBossCharTypes.size(),
            g_voiceKeyCache.size(),
            g_bossDlgEvents.size(),
            g_wkShowdownDlgCount,
            g_isildurShowdownDlgCount,
            g_suladanShowdownDlgCount,
            g_helmShowdownDlgCount,
            g_sistersShowdownDlgCount,
            g_balrogShowdownDlgCount,
            g_sauronShowdownDlgCount,
            g_annatarShowdownDlgCount,
            g_baranorShowdownDlgCount);
    }

    void RestoreRuntimeHooks()
    {
        g_runtimeHooksReady.store(false, std::memory_order_release);
        RestoreInlineHook(g_applyDamageHook);
        RestoreInlineHook(g_lookupLocStrHook);
        RestoreInlineHook(g_isDialogSuppressedHook);
        RestoreInlineHook(g_evalDialogEventHook);
        RestoreInlineHook(g_dispatchAudioKeyLuaHook);
        RestoreInlineHook(g_dispatchAudioKeyEvt9Hook);
        RestoreInlineHook(g_dispatchAudioKeyEntHook);
        RestoreInlineHook(g_dispatchAudioKeyHook);
        RestoreInlineHook(g_spawnMountHook);
        RestoreInlineHook(g_setMountCoreHook);
        RestoreInlineHook(g_playerCombatTickHook);
        RestoreInlineHook(g_playerUpdateHook);
        RestoreInlineHook(g_shouldDmgAlignHook);
        RestoreInlineHook(g_spawnCharFmHook);
        RestoreInlineHook(g_summonActionHook);
        RestoreInlineHook(g_queueFmSpawnHook);
        RestoreInlineHook(g_queueFmSpawnExecHook);
        RestoreInlineHook(g_spawnerAssaultHook);
        RestoreInlineHook(g_spawnGateInnerHook);
        RestoreInlineHook(g_spawnGateHook);
        RestoreInlineHook(g_isBundleLoadedHook);
        g_origApplyDamageInternal = nullptr;
        g_origIsDialogSuppressed = nullptr;
        g_origEvalDialogEvent = nullptr;
        g_origDispatchAudioKeyLua = nullptr;
        g_origDispatchAudioKeyEvt9 = nullptr;
        g_origDispatchAudioKeyEnt = nullptr;
        g_origDispatchAudioKey = nullptr;
        g_origSpawnMountForRider = nullptr;
        g_origSetMountCore = nullptr;
        g_origPlayerCombatTick = nullptr;
        g_origPlayerUpdate = nullptr;
        g_origShouldDamageByAlignment = nullptr;
        g_origSpawnCharacterFromFM = nullptr;
        g_origSummonAction = nullptr;
        g_origQueueFmSpawn = nullptr;
        g_origQueueFmSpawnExecute = nullptr;
        g_origSpawnerAssault = nullptr;
        g_origSpawnGateInner = nullptr;
        g_origSpawnGate = nullptr;
        g_origIsBundleLoaded = nullptr;
    }

    Address FindGameDatabase(HMODULE game)
    {
        const char path[] = "database\\game\\game.gamedb";
        Pattern pattern;
        pattern.bytes = { 0, 0, 0, 0, 0, 0, 0, 0, 0, 0 };
        pattern.mask = "xx??????xx";
        for (const char ch : path)
        {
            pattern.bytes.push_back(static_cast<std::uint8_t>(ch));
            pattern.mask.push_back('x');
        }
        int matches = 0;
        const Address location = FindPattern(game, pattern, matches);
        if (!location)
            return 0;
        Address database = 0;
        return Read(location + 2, database) ? database : 0;
    }

    bool ReadCatalog(Address database, const char* wantedList, std::vector<CatalogItem>& output)
    {
        Address listArray = 0;
        if (!Read(database + 0x50, listArray) || !listArray)
            return false;

        Address list = 0;
        for (std::size_t i = 0; i < 3000; ++i)
        {
            const Address entry = listArray + 0x58 * i;
            Address namePointer = 0;
            std::string name;
            if (!Read(entry, namePointer) || !ReadCString(namePointer, name))
                continue;
            if (name == wantedList)
            {
                list = entry;
                break;
            }
        }
        if (!list)
            return false;

        std::int32_t count = 0;
        Address entries = 0;
        if (!Read(list + 0x28, count) || !Read(list + 0x38, entries) || count < 0 || count > 50000 || !entries)
            return false;

        output.clear();
        output.reserve(static_cast<std::size_t>(count));
        for (std::int32_t i = 0; i < count; ++i)
        {
            const Address item = entries + 0x28 * static_cast<Address>(i);
            Address itemNamePointer = 0;
            std::string itemName;
            if (Read(item + 0x20, itemNamePointer) && ReadCString(itemNamePointer, itemName))
                output.push_back({ std::move(itemName), item });
        }
        return !output.empty();
    }

    std::string NormalizeCatalogKey(const std::string& s)
    {
        std::string out;
        out.reserve(s.size());
        for (unsigned char c : s)
            out.push_back((c == '.') ? '/' : static_cast<char>(std::tolower(c)));
        return out;
    }

    bool ReadCatalogNormalized(Address database, const char* wantedNorm, std::vector<CatalogItem>& output, std::string* outMatched, std::string* outAudioSample)
    {
        Address listArray = 0;
        if (!Read(database + 0x50, listArray) || !listArray)
            return false;

        Address list = 0;
        int audioSamples = 0;
        for (std::size_t i = 0; i < 4096; ++i)
        {
            const Address entry = listArray + 0x58 * i;
            Address namePointer = 0;
            std::string name;
            if (!Read(entry, namePointer) || !ReadCString(namePointer, name))
                continue;
            if (outAudioSample && audioSamples < 8 && ContainsInsensitive(name, "audio"))
            {
                if (!outAudioSample->empty())
                    *outAudioSample += ",";
                *outAudioSample += name;
                ++audioSamples;
            }
            if (NormalizeCatalogKey(name) == wantedNorm)
            {
                list = entry;
                if (outMatched)
                    *outMatched = name;
                break;
            }
        }
        if (!list)
            return false;

        std::int32_t count = 0;
        Address entries = 0;
        if (!Read(list + 0x28, count) || !Read(list + 0x38, entries) || count < 0 || count > 50000 || !entries)
            return false;

        output.clear();
        output.reserve(static_cast<std::size_t>(count));
        for (std::int32_t i = 0; i < count; ++i)
        {
            const Address item = entries + 0x28 * static_cast<Address>(i);
            Address itemNamePointer = 0;
            std::string itemName;
            if (Read(item + 0x20, itemNamePointer) && ReadCString(itemNamePointer, itemName))
                output.push_back({ std::move(itemName), item });
        }
        return !output.empty();
    }

    void ResolveTarGorothRecords()
    {
        g_tgRecords = {};
        auto fnGetByName = ResolveFn<void*(__fastcall*)(const char*)>(Rva::GetRecordByName);

        // Tar-Goroth (Balrog)
        g_tgRecords.charBalrog = FindRecordExact(g_classes, "Balrog");
        g_tgRecords.treeBalrog = FindRecordExact(g_combatTrees, "AI_Balrog");
        g_tgRecords.persSilent = FindRecordExact(g_personalities, "Damaged814_Nonverbal_psa_HyperBreathe");
        if (!g_tgRecords.persSilent)
            g_tgRecords.persSilent = FindRecordExact(g_personalities, "Damaged901_Undead_pss_Moaner");
        g_tgRecords.roleEmpty = FindRecordExact(g_roles, "_Role_EmptyString");
        g_tgRecords.roleSisters = FindRecordExact(g_roles, "DLC3_NazgulTwins");
        g_tgRecords.tribeSauron = FindRecordExact(g_tribes, "TribeDef_Sauron");
        if (!g_tgRecords.tribeSauron)
            g_tgRecords.tribeSauron = FindRecordExact(g_tribes, "TribeDef_Tribeless");
        g_tgRecords.rarityLegendary = FindRecordExact(g_rarities, "OrcRarity_Legendary");
        g_tgRecords.pickerLegendary = FindRecordExact(g_traitPickers, "Picker_OrcRarity_Legendary");
        g_tgRecords.equipWhip = FindRecordExact(g_weaponData, "Balrog_Melee_Whip");
        g_tgRecords.dynBundleWhip = FindRecordExact(g_dynBundles, "Balrog_1H_Whip");
        if (!g_tgRecords.dynBundleWhip && fnGetByName)
            g_tgRecords.dynBundleWhip = reinterpret_cast<Address>(fnGetByName("Balrog_1H_Whip"));
        g_tgRecords.itemMeleeWhip = FindRecordExact(g_items, "Balrog_Melee_Whip");
        g_tgRecords.itemRangedWhip = FindRecordExact(g_items, "Balrog_Ranged_Whip");
        g_tgRecords.itemHeadFx = FindRecordExact(g_items, "Balrog_Head_FX");
        g_whipDyn.Reset(g_tgRecords.equipWhip, g_tgRecords.dynBundleWhip);

        // O Rei Bruxo de Angmar (Witch-king)
        g_tgRecords.charWitchKing = FindRecordExact(g_classes, "WitchKing");
        g_tgRecords.treeWitchKing = FindRecordExact(g_combatTrees, "AI_WitchKing");
        // Use Balrog's silent nonverbal personality so Witch-king never speaks Uruk voice lines
        g_tgRecords.persWitchKing = g_tgRecords.persSilent;
        // Prefer clean non-Orc Nazgul/Undead tribe (0 armor sets, 0 Orc weapons)
        g_tgRecords.tribeMystic = FindRecordExact(g_tribes, "TribeDef_NazgulTwins");
        if (!g_tgRecords.tribeMystic)
            g_tgRecords.tribeMystic = FindRecordExact(g_tribes, "TribeDef_Undead");
        if (!g_tgRecords.tribeMystic)
            g_tgRecords.tribeMystic = g_tgRecords.tribeSauron;
        g_tgRecords.equipWkMace = FindRecordExact(g_weaponData, "Nazgul_1HB_WitchKing");
        g_tgRecords.dynBundleWkMace = FindRecordExact(g_dynBundles, "Nazgul_1HB_WitchKing");
        if (!g_tgRecords.dynBundleWkMace && fnGetByName)
            g_tgRecords.dynBundleWkMace = reinterpret_cast<Address>(fnGetByName("Nazgul_1HB_WitchKing"));
        g_tgRecords.itemWkMace = FindRecordExact(g_items, "Nazgul_1HB_WitchKing");
        g_tgRecords.itemWkCurse = FindRecordExact(g_items, "Nazgul_Ranged_Curse_Generic");
        g_tgRecords.itemWkCurseCantPath = FindRecordExact(g_items, "Nazgul_Ranged_Curse_CantPath");
        g_tgRecords.itemWkRageAoe = FindRecordExact(g_items, "Nazgul_WitchKing_Rage_Ranged_AOE");
        g_tgRecords.itemIAmWk = FindRecordExact(g_items, "I_Am_Nazgul_WitchKing");
        g_tgRecords.itemBrokenEvent = FindRecordExact(g_items, "EventItem_I_Am_Broken");
        g_tgRecords.itemUnbreakable = FindRecordExact(g_items, "Unbreakable");
        g_wkMaceDyn.Reset(g_tgRecords.equipWkMace, g_tgRecords.dynBundleWkMace);

        // Isildur (Nazgul - Permanent Warform Boss)
        g_tgRecords.charIsildur = FindRecordExact(g_classes, "Nazgul_Isildur");
        g_tgRecords.treeIsildur = FindRecordExact(g_combatTrees, "AI_Nazgul_Isildur");
        g_tgRecords.persIsildur = g_tgRecords.persSilent;
        g_tgRecords.equipIsSword = FindRecordExact(g_weaponData, "Nazgul_1HS_Isildur");
        g_tgRecords.dynBundleIsSword = FindRecordExact(g_dynBundles, "Nazgul_1HS_Isildur");
        if (!g_tgRecords.dynBundleIsSword && fnGetByName)
            g_tgRecords.dynBundleIsSword = reinterpret_cast<Address>(fnGetByName("Nazgul_1HS_Isildur"));
        g_tgRecords.itemIsSword = FindRecordExact(g_items, "Nazgul_1HS_Isildur");
        g_tgRecords.itemIsFinalBattle = FindRecordExact(g_items, "Nazgul_Isildur_FinalBattle");
        g_tgRecords.itemIsWarform = FindRecordExact(g_items, "GP_B4_Isildur_WarForm");
        g_tgRecords.itemIAmIsildur = FindRecordExact(g_items, "I_Am_Nazgul_Isildur");
        g_isSwordDyn.Reset(g_tgRecords.equipIsSword, g_tgRecords.dynBundleIsSword);

        // Nazgul Sisters (Twin Bosses - Native Monolith Role + Mount 2-in-1)
        g_tgRecords.charTwin1 = FindRecordExact(g_classes, "Nazgul_Twin_1");
        g_tgRecords.charTwin2 = FindRecordExact(g_classes, "Nazgul_Twin_2");
        g_tgRecords.treeSisters = FindRecordExact(g_combatTrees, "AI_Nazgul_Twin");
        g_tgRecords.persSisters = g_tgRecords.persSilent;
        g_tgRecords.equipSickleChain = FindRecordExact(g_weaponData, "Nazgul_Misc_SickleChain");
        g_tgRecords.dynBundleSickleChain = FindRecordExact(g_dynBundles, "Nazgul_Misc_SickleChain");
        if (!g_tgRecords.dynBundleSickleChain && fnGetByName)
            g_tgRecords.dynBundleSickleChain = reinterpret_cast<Address>(fnGetByName("Nazgul_Misc_SickleChain"));
        g_tgRecords.itemSickleChain = FindRecordExact(g_items, "Nazgul_Melee_Chain_Kusarigama");
        g_tgRecords.itemSistersCluster = FindRecordExact(g_items, "DLC3_Nazgul_Twins_Ranged_Cluster");
        g_tgRecords.itemWkCurseFar = FindRecordExact(g_items, "Nazgul_Ranged_Curse_Generic_Far");
        g_tgRecords.itemIAmNazgulGeneric = FindRecordExact(g_items, "I_Am_Nazgul_Generic");
        g_tgRecords.pickerTwinMount = FindRecordExact(g_traitPickers, "PickerDLC3_Nazgul_2_Mount");
        g_tgRecords.charTypeNazgul = FindRecordExact(g_combatCharTypes, "AI_Nazgul");
        g_tgRecords.charTypeBaranor = FindRecordExact(g_combatCharTypes, "Gondorian");
        g_tgRecords.aiCharTypeBaranor = FindRecordExact(g_aiCharTypes, "Family_Hallas");
        g_tgRecords.aiTplTwin2 = FindRecordExact(g_aiTemplates, "Nazgul_Twin_2");
        g_sickleChainDyn.Reset(g_tgRecords.equipSickleChain, g_tgRecords.dynBundleSickleChain);

        // Suladan (ArPharazon - Head-Exploder Curse Dome Boss)
        g_tgRecords.charSuladan = FindRecordExact(g_classes, "Nazgul_ArPharazon");
        g_tgRecords.treeSuladan = FindRecordExact(g_combatTrees, "AI_Nazgul_ArPharazon");
        g_tgRecords.persSuladan = g_tgRecords.persSilent;
        g_tgRecords.equipSulSword = FindRecordExact(g_weaponData, "Nazgul_1HS_Suladan");
        g_tgRecords.dynBundleSulSword = FindRecordExact(g_dynBundles, "Nazgul_1HS_Suladan");
        if (!g_tgRecords.dynBundleSulSword && fnGetByName)
            g_tgRecords.dynBundleSulSword = reinterpret_cast<Address>(fnGetByName("Nazgul_1HS_Suladan"));
        g_tgRecords.itemSulSword = FindRecordExact(g_items, "Nazgul_1HS_Suladan");
        g_tgRecords.itemIAmSuladan = FindRecordExact(g_items, "I_Am_Nazgul_ArPharazon");
        g_sulSwordDyn.Reset(g_tgRecords.equipSulSword, g_tgRecords.dynBundleSulSword);

        // Helm Hammerhand (Nazgul - Drake Summon, Ghuls, AOE Slam & WarHammer)
        g_tgRecords.charHelm = FindRecordExact(g_classes, "Nazgul_Hammerhand");
        g_tgRecords.treeHelm = FindRecordExact(g_combatTrees, "AI_Nazgul_Hammerhand");
        g_tgRecords.persHelm = g_tgRecords.persSilent;
        g_tgRecords.equipHelmHammer = FindRecordExact(g_weaponData, "Nazgul_1HB_WarHammer");
        g_tgRecords.dynBundleHelmHammer = FindRecordExact(g_dynBundles, "Nazgul_1HB_WarHammer");
        if (!g_tgRecords.dynBundleHelmHammer && fnGetByName)
            g_tgRecords.dynBundleHelmHammer = reinterpret_cast<Address>(fnGetByName("Nazgul_1HB_WarHammer"));
        g_tgRecords.itemHelmHammer = FindRecordExact(g_items, "Nazgul_1HB_WarHammer");
        g_tgRecords.itemIAmHelm = FindRecordExact(g_items, "I_Am_Nazgul_Hammerhand");

        // Sauron (War Form ONLY - Stage 1: Spawn/Model/Preload/Menu F8; NEVER Sauron_FairForm!)
        g_tgRecords.charSauronWar = FindRecordExact(g_classes, "Sauron_WarForm");
        g_tgRecords.treeSauronWar = FindRecordExact(g_combatTrees, "AI_Sauron_WarForm");
        g_tgRecords.persSauronWar = g_tgRecords.persSilent;
        g_tgRecords.roleSauronWar = FindRecordExact(g_roles, "Role_Banished");
        if (!g_tgRecords.roleSauronWar)
            g_tgRecords.roleSauronWar = g_tgRecords.roleEmpty;
        g_tgRecords.equipSauronMace = FindRecordExact(g_weaponData, "Sauron_1HB_FlangedMace");
        g_tgRecords.dynBundleSauronMace = FindRecordExact(g_dynBundles, "Sauron_1HB_FlangedMace");
        if (!g_tgRecords.dynBundleSauronMace && fnGetByName)
            g_tgRecords.dynBundleSauronMace = reinterpret_cast<Address>(fnGetByName("Sauron_1HB_FlangedMace"));
        g_tgRecords.itemSauronMace = FindRecordExact(g_items, "Nazgul_Melee_Mace_SauronWar");
        g_tgRecords.itemIAmSauronWar = FindRecordExact(g_items, "I_Am_Nazgul_Sauron_War");

        // Annatar (Sauron_FairForm - Etapa 1: Spawn/Model/Preload/Menu F8/Combat/Anti-A-pose)
        g_tgRecords.charAnnatar = FindRecordExact(g_classes, "Sauron_FairForm");
        g_tgRecords.treeAnnatar = FindRecordExact(g_combatTrees, "AI_Sauron_FairForm");
        g_tgRecords.persAnnatar = g_tgRecords.persSilent;
        g_tgRecords.roleAnnatar = FindRecordExact(g_roles, "Role_Auditor");
        if (!g_tgRecords.roleAnnatar)
            g_tgRecords.roleAnnatar = g_tgRecords.roleEmpty;
        g_tgRecords.itemAnnatarSword = FindRecordExact(g_items, "Sauron_1HS_ElvenSwordT3");
        g_tgRecords.itemAnnatarHair = FindRecordExact(g_items, "Sauron_FairForm_Hair");
        g_tgRecords.equipAnnatarSword = FindRecordExact(g_weaponData, "Sauron_1HS_ElvenSwordT3");
        g_tgRecords.armorAnnatarHair = FindRecordExact(g_armorData, "AD_Sauron_FairForm_Hair");
        g_tgRecords.itemIAmAnnatar = FindRecordExact(g_items, "I_Am_Nazgul_Sauron_Fair");

        // Baranor (Stage 1: Gondorian_Baranor [0x851000A5], 95-bone human NPC, cloned tree/ct/hp/role)
        g_tgRecords.charBaranor = FindRecordExact(g_classes, "Gondorian_Baranor");
        g_tgRecords.treeBaranor = FindRecordExact(g_combatTrees, "_Base_AI_Gondorian_Named");
        if (!g_tgRecords.treeBaranor)
            g_tgRecords.treeBaranor = FindRecordExact(g_combatTrees, "AI_Gondorian_Baranor");
        g_tgRecords.persBaranor = g_tgRecords.persSilent;
        g_tgRecords.roleBaranor = FindRecordExact(g_roles, "Role_Unkillable_Merc");
        if (!g_tgRecords.roleBaranor)
            g_tgRecords.roleBaranor = g_tgRecords.roleEmpty;
        g_tgRecords.itemBaranorSword = FindRecordExact(g_items, "Gondorian_1HS_CaptainSword");
        g_tgRecords.baranorExtraItemCount = 0;
        static const char* kBaranorExtraItemNames[] = {
            "CounterBlock_1",
            "CounterBlock_2",
            "Item_Immune_Fire",
            "Item_Immune_Poison",
            "Item_Immune_Ranged",
            "Item_Immune_GrabKnockdown",
            "Item_Immune_Beast",
            "Item_Immune_Curse",
            "Item_Immune_Frost",
            "Item_Immune_Stealth",
            "GP_Fake_Barrows_Pickup_02", // v92/v93 cloned ally-safe Fire Grenade item [0x6E400011]
            "Item_Resistant_Combat",     // v101 Super Armor parity with WK/Annatar/Sauron_WF [0x6E40078F]
            "Unbreakable",               // v101 prevents Broken/Domination loop [0x6E400AB9]
        };
        for (const char* iname : kBaranorExtraItemNames)
        {
            const Address irec = FindRecordExact(g_items, iname);
            if (irec && g_tgRecords.baranorExtraItemCount < g_tgRecords.baranorExtraItems.size())
                g_tgRecords.baranorExtraItems[g_tgRecords.baranorExtraItemCount++] = irec;
        }
        g_tgRecords.tribeGondor = FindRecordExact(g_tribes, "TribeDef_Gondor");
        if (!g_tgRecords.tribeGondor)
            g_tgRecords.tribeGondor = g_tgRecords.tribeSauron;

        // Idril (#10: Gondorian_Idril [0x851000AA], 90-bone idril_base.skel, agile 16 AI_Idril_* attacks + Fire Bomb)
        g_tgRecords.charIdril = FindRecordExact(g_classes, "Gondorian_Idril");
        g_tgRecords.treeIdril = FindRecordExact(g_combatTrees, "AI_Gondorian_Idril");
        g_tgRecords.persIdril = g_tgRecords.persSilent;
        g_tgRecords.roleIdril = FindRecordExact(g_roles, "Role_GoldPathAct1_Goroth");
        if (!g_tgRecords.roleIdril)
            g_tgRecords.roleIdril = g_tgRecords.roleEmpty;
        g_tgRecords.itemIdrilSword = FindRecordExact(g_items, "Gondorian_1HS_Longsword");
        g_tgRecords.itemIdrilHair = FindRecordExact(g_items, "Idril_Hair");
        g_tgRecords.itemIdrilInfBleed = FindRecordExact(g_items, "Item_InfiniteBleedOut");
        g_tgRecords.idrilExtraItemCount = 0;
        static const char* kIdrilExtraItemNames[] = {
            "CounterBlock_1",
            "CounterBlock_2",
            "Item_Immune_Fire",
            "Item_Immune_Poison",
            "Item_Immune_Ranged",
            "Item_Immune_GrabKnockdown",
            "Item_Immune_Beast",
            "Item_Immune_Curse",
            "Item_Immune_Frost",
            "Item_Immune_Stealth",
            "Item_Resistant_Combat",
            "Unbreakable",
        };
        for (const char* iname : kIdrilExtraItemNames)
        {
            const Address irec = FindRecordExact(g_items, iname);
            if (irec && g_tgRecords.idrilExtraItemCount < g_tgRecords.idrilExtraItems.size())
                g_tgRecords.idrilExtraItems[g_tgRecords.idrilExtraItemCount++] = irec;
        }
        // Castamir (#11: Gondorian_Castamir [0x85100016], 95-bone castamir.embb, 135k HP Tank Commander)
        g_tgRecords.charCastamir = FindRecordExact(g_classes, "Gondorian_Castamir");
        g_tgRecords.treeCastamir = FindRecordExact(g_combatTrees, "AI_Gondorian_Castamir");
        g_tgRecords.persCastamir = g_tgRecords.persSilent;
        g_tgRecords.roleCastamir = FindRecordExact(g_roles, "Role_GP_Orc3_Chief");
        if (!g_tgRecords.roleCastamir)
            g_tgRecords.roleCastamir = g_tgRecords.roleEmpty;
        g_tgRecords.itemCastamirSword = FindRecordExact(g_items, "Gondorian_1HS_CaptainSword");
        g_tgRecords.itemCastamirInfBleed = FindRecordExact(g_items, "Item_InfiniteBleedOut");
        g_tgRecords.castamirExtraItemCount = 0;
        static const char* kCastamirExtraItemNames[] = {
            "CounterBlock_1",
            "CounterBlock_2",
            "Item_Immune_Fire",
            "Item_Immune_Poison",
            "Item_Immune_Ranged",
            "Item_Immune_GrabKnockdown",
            "Item_Immune_Beast",
            "Item_Immune_Curse",
            "Item_Immune_Frost",
            "Item_Immune_Stealth",
            "Item_Quirk_Fearless",
            "Item_Resistant_Combat",
            "Unbreakable",
        };
        for (const char* cname : kCastamirExtraItemNames)
        {
            const Address crec = FindRecordExact(g_items, cname);
            if (crec && g_tgRecords.castamirExtraItemCount < g_tgRecords.castamirExtraItems.size())
                g_tgRecords.castamirExtraItems[g_tgRecords.castamirExtraItemCount++] = crec;
        }
        static const char* kVoiceKeyNames[15] = {
            "dx_Ca03_070d_BalrogCombat",
            "char_bip_amb_hoe",
            "dx_Bl04_049_IsuldurCombat",
            "wra_bow_hvy_impact_troll_01",
            "", // v0.9.5: removed ambient wld_wind_MP_cliff_gust_stp (0xA6E04848)
            "wra_proj_wa_flee_arrw",
            "dx_Bl04_040_IsildurTaunt",
            "dx_BlS03_010_NazgulIntro",
            "dx_Bl03_040_HelmCombat",
            "dx_Ca03_040b_BalrogCombat",
            "dx_Fi01_220g_SauronWarFormCbt",
            "wld_fire_lantern_day", // v88: Annatar exclusive AudioHook.Key [0xA6E00008]
            "dx_b_sbx_Mark_D3REa_Galadriel_01_d3", // v99: Baranor exclusive Option B AudioHook.Key [0xA6E0000D]
            "cbt_sync_stab_dry", // v104: Idril exclusive Option B AudioHook.Key [0xA6E00014]
            "dx_D3FMP_020a_010_ws1", // v109: Castamir exclusive Option B AudioHook.Key [0xA6E00018]
        };
        static const std::int8_t kVoiceKeyOwners[15] = { 0, 1, 2, 3, 4, 5, 2, 99, 5, 0, 6, 7, 8, 9, 10 };
        for (int i = 0; i < 15; ++i)
        {
            g_tgRecords.bossVoiceKeys[i] = (kVoiceKeyNames[i][0] != '\0') ? FindRecordExact(g_audioHookKeys, kVoiceKeyNames[i]) : 0;
            g_tgRecords.bossVoiceKeyOwner[i] = kVoiceKeyOwners[i];
        }
        // v0.9.5: Populate pointer-exact Boss Dialog.Event table for 0x54E700 / 0x54EAD0 mute.
        g_bossDlgEvents.clear();
        auto addDlgEvent = [](Address ptr, std::int8_t owner)
        {
            if (ptr && owner >= 0 && owner < 11)
                g_bossDlgEvents.push_back({ ptr, owner });
        };
        static const struct { const char* name; std::int8_t owner; } kModDlgEvents[] = {
            { "dx_Ca03_070d_BalrogCombat",       0 }, // BG online 0x8EB005D6
            { "dx_Ra03_140_050_CaptainMulti5Br1",0 }, // BG campaign 0x8EB00022
            { "dx_Fi01_190b_WitchKingCombat",    1 }, // WK online 0x8EB028B3
            { "vx_CeleExertHvy",                 1 }, // WK campaign 0x8EB00078
            { "dx_Bl04_049_IsildurCombat",       2 }, // IS online 0x8EB021FA
            { "vx_char_trait_primalroar_yell",   2 }, // IS campaign 0x8EB00089
            { "dx_n_cbt_NazgulCombat_D3FVO",     3 }, // SIS online 0x8EB02993
            { "vx_OlogFlameThrower",             3 }, // SIS campaign 0x8EB001BB
            { "dx_Bl015_030_SuladanCombat",      4 }, // SUL online 0x8EB02D53
            { "dx_Sh02_070_SlaughterDeathtaunt", 4 }, // SUL campaign 0x8EB0026C
            { "vx_OlogReactScared",              5 }, // HM online 0x8EB0009C
            { "dx_seq_ZonMinMor4001D_orc4",      5 }, // HM campaign 0x8EB002B7
            { "dx_Bl03_040_HelmCombat",          5 }, // HM vanilla 0x8EB02C13
            { "dx_seq_ZonMinMor2001A_orc4",      6 }, // SRNWF online 0x8EB0040C (v82)
            { "dx_Ra03_140_020_CaptainMulti2Br1",6 }, // SRNWF campaign 0x8EB00862 (v82)
            { "dx_Fi01_220g_SauronWarFormCbt",   6 }, // SRNWF vanilla bucket 0x8EB00A63
            { "dx_Fi01_220e_SauronTransform",    6 }, // SRNWF vanilla bucket 0x8EB0238C
            { "dx_Fi01_220a_SauronCombat",       6 }, // SRNWF vanilla bucket 0x8EB04117
            { "dx_Fi01_220f_020_Sauron",         6 }, // SRNWF standalone 0x8EB00BF9
            { "dx_Fi01_220a_010_Sauron",         7 }, // ANN showdown trigger 0x8EB0360D (v88)
            { "dx_Fi01_220a_020_Sauron",         6 },
            { "dx_Fi01_220a_050_Sauron",         6 },
            { "dx_Fi01_220a_060_Sauron",         6 },
            { "dx_pr_sh_OriginRole188_NoBody",   7 }, // ANN online 0x8EB00A7D (v88)
            { "dx_n_cbt_AbilityAgility_ALT",     7 }, // ANN campaign 0x8EB00C57 (v88)
            { "dx_SotPIsland_SC_010_WarchiefShowdown", 8 }, // BAR Option B combat 0x8EB00218 (36 External.pck atoms, v102)
            { "dx_pr_sh_NPCSavior_Baranor",      8 }, // BAR exclusive showdown 0x8EB01F02 (BKHD+RIFF in presentations_ptbr.arch06)
            { "wld_felbeast_flyby",              9 }, // IDR Option B combat 0x8EB00D32 (11 curated PT-BR atoms, v104)
            { "dx_pr_sh_NPCSavior_Idril",        9 }, // IDR exclusive showdown 0x8EB0000D (8 curated PT-BR atoms, v104)
            { "dx_seq_ZonMinIth2003B_orc4",     10 }, // CAS Option B combat 0x8EB00E1C (7 GVM=1 PT-BR atoms, v109)
            { "OLD_dx_BlS02_090_01EltarielRZ",  10 }, // CAS silent showdown 0x8EB00155 (v109)
        };
        for (const auto& entry : kModDlgEvents)
            addDlgEvent(FindRecordExact(g_dialogEvents, entry.name), entry.owner);
        for (const auto& item : g_dialogEvents)
        {
            if (!item.value || item.name.empty()) continue;
            std::string lo = item.name;
            for (char& ch : lo) ch = static_cast<char>(std::tolower(static_cast<unsigned char>(ch)));
            // Explicitly exclude Talion / Eltariel / Celebrimbor / Orc / generic ally records
            if (lo.find("talion") != std::string::npos || lo.find("eltariel") != std::string::npos ||
                lo.find("celebrimbor") != std::string::npos || lo.find("_cb") != std::string::npos ||
                lo.find("orc") != std::string::npos || lo.find("olog") != std::string::npos ||
                lo.find("olg") != std::string::npos || lo.find("uruk") != std::string::npos ||
                lo.find("fortdeffail") != std::string::npos || lo.find("savior") != std::string::npos ||
                lo.find("bleedout") != std::string::npos || lo.find("folbleed") != std::string::npos ||
                lo.find("fixer") != std::string::npos || lo.find("ranger") != std::string::npos ||
                lo.find("player") != std::string::npos)
                continue;
            if (lo.find("balrogcombat") != std::string::npos)
                addDlgEvent(item.value, 0);
            else if (lo.find("witchkingcombat") != std::string::npos || lo.find("witchkingsummon") != std::string::npos ||
                     lo.find("dx_fi01_190b_") != std::string::npos || lo.find("dx_fi01_190c_040_witchking") != std::string::npos ||
                     lo.find("dx_fi01_190d_") != std::string::npos || lo.find("dx_sh03_060b_010_witchking") != std::string::npos ||
                     lo.find("fi01_190a_nazgulcombatmale") != std::string::npos)
                addDlgEvent(item.value, 1);
            else if (lo.find("isildurcombat") != std::string::npos || lo.find("isuldurcombat") != std::string::npos ||
                     lo.find("isildurtaunt") != std::string::npos)
                addDlgEvent(item.value, 2);
            else if (lo.find("nazgulcombat_d3f") != std::string::npos || lo.find("gennazgulcombat_female") != std::string::npos ||
                     lo.find("nazgulcombatwkfemale") != std::string::npos ||
                     ((lo.find("dx_d3fvo_040a_") != std::string::npos || lo.find("dx_d3fvo_040_") != std::string::npos || lo.find("dx_d3fvo_050_010_") != std::string::npos) &&
                      (lo.find("nazgul4") != std::string::npos || lo.find("nazgul5") != std::string::npos)))
                addDlgEvent(item.value, 3);
            else if (lo.find("suladancombat") != std::string::npos ||
                     (lo.find("dx_bl015_030_") != std::string::npos && lo.find("suladan") != std::string::npos))
                addDlgEvent(item.value, 4);
            else if (lo.find("helmcombat") != std::string::npos ||
                     ((lo.find("dx_bl03_040_") != std::string::npos || lo.find("dx_bl03_050_") != std::string::npos ||
                       lo.find("dx_bl03_053a_") != std::string::npos || lo.find("dx_bl03_057a_") != std::string::npos) &&
                      lo.find("_helm") != std::string::npos))
                addDlgEvent(item.value, 5);
        }
        // v0.10.6: Explicitly register Isildur Showdown trigger + 12 curated PT-BR lines for F8 Mute (owner=2, no bypass).
        g_dlgIsildurShowdownTrigger = FindRecordExact(g_dialogEvents, "dx_Fi01_050_010_Isildur");
        addDlgEvent(g_dlgIsildurShowdownTrigger, 2);
        g_isildurShowdownDlgPool.fill(0);
        g_isildurShowdownBag.fill(0);
        g_isildurShowdownBagPos = 0;
        g_isildurShowdownLastIdx.store(-1, std::memory_order_relaxed);
        g_isildurShowdownDlgCount = 0;
        static const char* kIsildurShowdownDlgNames[12] = {
            "dx_Fi01_060a_020_Isildur",
            "dx_Fi01_060a_030_Isildur",
            "dx_Fi01_060a_040_Isildur",
            "dx_Bl04_040_010_Isildur",
            "dx_Bl04_040_020_Isildur",
            "dx_Bl04_040_030_Isildur",
            "dx_Bl04_047_010_Isildur",
            "dx_Bl04_049_020_Isildur",
            "dx_Bl04_049_030_Isildur",
            "dx_Bl04_050_010_Isildur",
            "dx_Bl04_050_011_Isildur",
            "dx_Bl04_050_020_Isildur",
        };
        for (const char* nm : kIsildurShowdownDlgNames)
        {
            const Address ptr = FindRecordExact(g_dialogEvents, nm);
            if (ptr)
            {
                addDlgEvent(ptr, 2);
                if (g_isildurShowdownDlgCount < g_isildurShowdownDlgPool.size())
                    g_isildurShowdownDlgPool[g_isildurShowdownDlgCount++] = ptr;
            }
        }
        // v0.10.7: Explicitly register Suladan Showdown silent trigger + 8 curated PT-BR lines for F8 Mute (owner=4, no bypass).
        g_dlgSuladanShowdownTrigger = FindRecordExact(g_dialogEvents, "dx_Bl015_030_320_Suladan");
        addDlgEvent(g_dlgSuladanShowdownTrigger, 4);
        g_suladanShowdownDlgPool.fill(0);
        g_suladanShowdownBag.fill(0);
        g_suladanShowdownBagPos = 0;
        g_suladanShowdownLastIdx.store(-1, std::memory_order_relaxed);
        g_suladanShowdownDlgCount = 0;
        static const char* kSuladanShowdownDlgNames[8] = {
            "dx_Bl015_030_010_Suladan",
            "dx_Bl015_030_280_Suladan",
            "dx_Bl015_030_290_Suladan",
            "dx_Bl015_030_300_Suladan",
            "dx_Bl015_030_330_Suladan",
            "dx_Bl015_030_240_Suladan",
            "dx_Bl015_030_270_Suladan",
            "dx_Bl015_030_310_Suladan",
        };
        for (const char* nm : kSuladanShowdownDlgNames)
        {
            const Address ptr = FindRecordExact(g_dialogEvents, nm);
            if (ptr)
            {
                addDlgEvent(ptr, 4);
                if (g_suladanShowdownDlgCount < g_suladanShowdownDlgPool.size())
                    g_suladanShowdownDlgPool[g_suladanShowdownDlgCount++] = ptr;
            }
        }
        // v0.10.8: Explicitly register Helm Hammerhand Showdown silent trigger + 15 curated PT-BR lines for F8 Mute (owner=5, no bypass).
        //          Includes Bl02_* lines that were previously mute=False!
        g_dlgHelmShowdownTrigger = FindRecordExact(g_dialogEvents, "dx_Bl02_070_010_Helm");
        addDlgEvent(g_dlgHelmShowdownTrigger, 5);
        g_helmShowdownDlgPool.fill(0);
        g_helmShowdownBag.fill(0);
        g_helmShowdownBagPos = 0;
        g_helmShowdownLastIdx.store(-1, std::memory_order_relaxed);
        g_helmShowdownDlgCount = 0;
        static const char* kHelmShowdownDlgNames[15] = {
            "dx_Bl02_050_010_Helm",
            "dx_Bl02_080_010_Helm",
            "dx_Bl02_090_010_Helm",
            "dx_Bl03_057a_040_Helm",
            "dx_Bl03_040_010_Helm",
            "dx_Bl03_040_020_Helm",
            "dx_Bl03_040_030_Helm",
            "dx_Bl03_050_010_Helm",
            "dx_Bl03_050_020_Helm",
            "dx_Bl03_053a_010_Helm",
            "dx_Bl03_053a_020_Helm",
            "dx_Bl03_053a_030_Helm",
            "dx_Bl03_057a_010_Helm",
            "dx_Bl03_057a_020_Helm",
            "dx_Bl03_057a_030_Helm",
        };
        for (const char* nm : kHelmShowdownDlgNames)
        {
            const Address ptr = FindRecordExact(g_dialogEvents, nm);
            if (ptr)
            {
                addDlgEvent(ptr, 5);
                if (g_helmShowdownDlgCount < g_helmShowdownDlgPool.size())
                    g_helmShowdownDlgPool[g_helmShowdownDlgCount++] = ptr;
            }
        }
        // v0.10.9: Explicitly register Nazgul Sisters Showdown silent trigger + 12 curated PT-BR lines for F8 Mute (owner=3, no bypass).
        //          Includes Bl01_060_*, Fi01_190a_100 and 0x8EB03467 that were previously mute=False individually!
        g_dlgSistersShowdownTrigger = FindRecordExact(g_dialogEvents, "dx_D3FVO_010_010_Nazgul5_RZ");
        addDlgEvent(g_dlgSistersShowdownTrigger, 3);
        g_sistersShowdownDlgPool.fill(0);
        g_sistersShowdownBag.fill(0);
        g_sistersShowdownBagPos = 0;
        g_sistersShowdownLastIdx.store(-1, std::memory_order_relaxed);
        g_sistersShowdownDlgCount = 0;
        static const char* kSistersShowdownDlgNames[12] = {
            "dx_Bl01_060_605_Nazgul4",
            "dx_Bl01_060_606_Nazgul4",
            "dx_Bl01_060_670_Nazgul4",
            "dx_Bl01_060_720_Nazgul5",
            "dx_Bl01_060_730_Nazgul5",
            "dx_Bl01_060_770_Nazgul5",
            "dx_Bl01_060_780_Nazgul5",
            "dx_Bl01_060_790_Nazgul5",
            "dx_Bl01_060_800_Nazgul5",
            "dx_D3FVO_040a_040_Nazgul4",
            "dx_D3FVO_040a_130_Nazgul5",
            "dx_Fi01_190a_100_Nazgul5",
        };
        for (const char* nm : kSistersShowdownDlgNames)
        {
            const Address ptr = FindRecordExact(g_dialogEvents, nm);
            if (ptr)
            {
                addDlgEvent(ptr, 3);
                if (g_sistersShowdownDlgCount < g_sistersShowdownDlgPool.size())
                    g_sistersShowdownDlgPool[g_sistersShowdownDlgCount++] = ptr;
            }
        }
        // v0.10.10: Explicitly register Tar-Goroth / Balrog Showdown trigger + 13 roar Dialog.Events for F8 Mute (owner=0, no bypass).
        g_dlgBalrogShowdownTrigger = FindRecordExact(g_dialogEvents, "dx_Ca02_080b_010_TarGoroth");
        addDlgEvent(g_dlgBalrogShowdownTrigger, 0);
        g_balrogShowdownDlgPool.fill(0);
        g_balrogShowdownBag.fill(0);
        g_balrogShowdownBagPos = 0;
        g_balrogShowdownLastIdx.store(-1, std::memory_order_relaxed);
        g_balrogShowdownDlgCount = 0;
        static const char* kBalrogShowdownDlgNames[13] = {
            "dx_Ca02_080b_020_TarGoroth",
            "dx_Ca02_080b_030_TarGoroth",
            "dx_Ca02_080b_040_TarGoroth",
            "dx_Ca02_080b_050_TarGoroth",
            "dx_Ca03_065a_010_TarGoroth",
            "dx_Ca03_065b_040_TarGoroth",
            "dx_Ca03_040b_010_TarGoroth",
            "dx_Ca03_040b_020_TarGoroth",
            "dx_Ca03_070d_010_TarGoroth",
            "dx_Ca03_070d_020_TarGoroth",
            "dx_Ca03_070d_030_TarGoroth",
            "dx_Ca03_070d_040_TarGoroth",
            "dx_Ca03_070d_050_TarGoroth",
        };
        for (const char* nm : kBalrogShowdownDlgNames)
        {
            const Address ptr = FindRecordExact(g_dialogEvents, nm);
            if (ptr)
            {
                addDlgEvent(ptr, 0);
                if (g_balrogShowdownDlgCount < g_balrogShowdownDlgPool.size())
                    g_balrogShowdownDlgPool[g_balrogShowdownDlgCount++] = ptr;
            }
        }
        // v0.11.4-dev: Explicitly register Sauron (War Form) Showdown trigger + 12 curated PT-BR lines for F8 Mute (owner=6, no bypass).
        g_dlgSauronShowdownTrigger = FindRecordExact(g_dialogEvents, "dx_Fi01_220a_030_Sauron");
        addDlgEvent(g_dlgSauronShowdownTrigger, 6);
        g_sauronShowdownDlgPool.fill(0);
        g_sauronShowdownBag.fill(0);
        g_sauronShowdownBagPos = 0;
        g_sauronShowdownLastIdx.store(-1, std::memory_order_relaxed);
        g_sauronShowdownDlgCount = 0;
        static const char* kSauronShowdownDlgNames[12] = {
            "dx_Fi01_220g_010_Sauron",
            "dx_Fi01_220g_020_Sauron",
            "dx_Fi01_220g_030_Sauron",
            "dx_Fi01_220g_040_Sauron",
            "dx_Fi01_220g_050_Sauron",
            "dx_Fi01_220g_060_Sauron",
            "dx_Fi01_220e_010_Sauron",
            "dx_Fi01_220e_020_Sauron",
            "dx_Fi01_220e_030_Sauron",
            "dx_Fi01_220f_020_Sauron",
            "dx_Fi01_220a_040_Sauron",
            "dx_Fi01_220a_070_Sauron",
        };
        for (const char* nm : kSauronShowdownDlgNames)
        {
            const Address ptr = FindRecordExact(g_dialogEvents, nm);
            if (ptr)
            {
                addDlgEvent(ptr, 6);
                if (g_sauronShowdownDlgCount < g_sauronShowdownDlgPool.size())
                    g_sauronShowdownDlgPool[g_sauronShowdownDlgCount++] = ptr;
            }
        }
        // v0.12.2-dev: Annatar (Fair Form) Showdown trigger (dx_Fi01_220a_010_Sauron [0x8EB0360D]) + 12 remaining PT-BR lines.
        g_dlgAnnatarShowdownTrigger = FindRecordExact(g_dialogEvents, "dx_Fi01_220a_010_Sauron");
        addDlgEvent(g_dlgAnnatarShowdownTrigger, 7);
        g_annatarShowdownDlgPool.fill(0);
        g_annatarShowdownBag.fill(0);
        g_annatarShowdownBagPos = 0;
        g_annatarShowdownLastIdx.store(-1, std::memory_order_relaxed);
        g_annatarShowdownDlgCount = 0;
        static const char* kAnnatarShowdownDlgNames[12] = {
            "dx_Fi01_220a_020_Sauron",
            "dx_Fi01_220a_030_Sauron",
            "dx_Fi01_220a_040_Sauron",
            "dx_Fi01_220a_050_Sauron",
            "dx_Fi01_220a_060_Sauron",
            "dx_Fi01_220a_070_Sauron",
            "dx_Fi01_220e_010_Sauron",
            "dx_Fi01_220e_020_Sauron",
            "dx_Fi01_220e_030_Sauron",
            "dx_Fi01_220f_020_Sauron",
            "dx_Fi01_220g_040_Sauron",
            "dx_Fi01_220g_050_Sauron",
        };
        for (const char* nm : kAnnatarShowdownDlgNames)
        {
            const Address ptr = FindRecordExact(g_dialogEvents, nm);
            if (ptr)
            {
                if (g_annatarShowdownDlgCount < g_annatarShowdownDlgPool.size())
                    g_annatarShowdownDlgPool[g_annatarShowdownDlgCount++] = ptr;
            }
        }
        // v0.14.12-dev: Baranor Showdown/Fight Pit exclusively uses dx_pr_sh_NPCSavior_Baranor [0x8EB01F02] (6 BKHD+RIFF lines).
        g_dlgBaranorShowdownTrigger = FindRecordExact(g_dialogEvents, "dx_pr_sh_NPCSavior_Baranor");
        addDlgEvent(g_dlgBaranorShowdownTrigger, 8);
        g_baranorShowdownDlgPool.fill(0);
        g_baranorShowdownBag.fill(0);
        g_baranorShowdownBagPos = 0;
        g_baranorShowdownLastIdx.store(-1, std::memory_order_relaxed);
        g_lastBaranorShowdownMs.store(0, std::memory_order_relaxed);
        g_baranorShowdownDlgCount = 0;
        static const char* kBaranorShowdownDlgNames[1] = {
            "dx_pr_sh_NPCSavior_Baranor",
        };
        for (const char* nm : kBaranorShowdownDlgNames)
        {
            const Address ptr = FindRecordExact(g_dialogEvents, nm);
            if (ptr)
            {
                addDlgEvent(ptr, 8);
                if (g_baranorShowdownDlgCount < g_baranorShowdownDlgPool.size())
                    g_baranorShowdownDlgPool[g_baranorShowdownDlgCount++] = ptr;
            }
        }
        g_dlgIdrilShowdownTrigger = FindRecordExact(g_dialogEvents, "dx_pr_sh_NPCSavior_Idril");
        g_lastIdrilShowdownMs.store(0, std::memory_order_relaxed);
        addDlgEvent(g_dlgIdrilShowdownTrigger, 9);
        g_dlgCastamirShowdownTrigger = FindRecordExact(g_dialogEvents, "OLD_dx_BlS02_090_01EltarielRZ");
        g_lastCastamirShowdownMs.store(0, std::memory_order_relaxed);
        g_castamirPitIntroOneShotPending.store(false, std::memory_order_relaxed);
        addDlgEvent(g_dlgCastamirShowdownTrigger, 10);
        std::sort(g_bossDlgEvents.begin(), g_bossDlgEvents.end(),
            [](const std::pair<Address, std::int8_t>& a, const std::pair<Address, std::int8_t>& b) {
                return a.first < b.first;
            });
        g_bossDlgEvents.erase(
            std::unique(g_bossDlgEvents.begin(), g_bossDlgEvents.end(),
                [](const std::pair<Address, std::int8_t>& a, const std::pair<Address, std::int8_t>& b) {
                    return a.first == b.first;
                }),
            g_bossDlgEvents.end());
        // v0.10.4: Resolve WK Showdown trigger + 9 curated PT-BR Dialog.Events (trigger excluded from pool -> always swapped=1).
        g_dlgWkShowdownTrigger = FindRecordExact(g_dialogEvents, "dx_Sh03_060b_010_WitchKing");
        g_wkShowdownDlgPool.fill(0);
        g_wkShowdownBag.fill(0);
        g_wkShowdownBagPos = 0;
        g_wkShowdownLastIdx.store(-1, std::memory_order_relaxed);
        g_wkShowdownDlgCount = 0;
        static const char* kWkShowdownDlgNames[9] = {
            "dx_Fi01_190b_020_WitchKing",
            "dx_Fi01_190b_040_WitchKing",
            "dx_Fi01_190b_050_WitchKing",
            "dx_Fi01_190b_060_WitchKing",
            "dx_Fi01_190b_070_WitchKing",
            "dx_Fi01_190c_040_WitchKing",
            "dx_sbx_FortDefFail_Y3_IL_Witchking",
            "dx_sbx_FortDefFail_Y2_IL_Witchking",
            "dx_sbx_FortDefFail_Y3_VO_Witchking",
        };
        for (const char* nm : kWkShowdownDlgNames)
        {
            const Address ptr = FindRecordExact(g_dialogEvents, nm);
            if (ptr && g_wkShowdownDlgCount < g_wkShowdownDlgPool.size())
                g_wkShowdownDlgPool[g_wkShowdownDlgCount++] = ptr;
        }
        g_tgRecords.charTypeFellBeast = FindRecordExact(g_combatCharTypes, "AI_FellBeast");
        g_tgRecords.charTypeBalrog = FindRecordExact(g_combatCharTypes, "AI_Balrog");
        g_tgRecords.alignPlayer = FindRecordExact(g_alignments, "Player");
        g_tgRecords.alignPlayerFollowerBeast = FindRecordExact(g_alignments, "PlayerFollower_Beast");
        g_tgRecords.alignBuddyFollowerBeast = FindRecordExact(g_alignments, "BuddyFollower_Beast");
        g_tgRecords.alignDuelistA = FindRecordExact(g_alignments, "Duelist_A");
        g_tgRecords.alignDuelistB = FindRecordExact(g_alignments, "Duelist_B");
        g_tgRecords.alignDuelistC = FindRecordExact(g_alignments, "Duelist_C");
        g_tgRecords.alignOrcFactionA = FindRecordExact(g_alignments, "Orc_FactionA");
        g_tgRecords.alignOrcFactionABeast = FindRecordExact(g_alignments, "Orc_FactionA_Beast");
        g_tgRecords.alignDlc3OrcFactionA = FindRecordExact(g_alignments, "DLC3_Orc_FactionA");
        g_tgRecords.alignEnemyAll = FindRecordExact(g_alignments, "EnemyFactionAligned_All");
        g_tgRecords.alignFellBeast = FindRecordExact(g_alignments, "FellBeast");
        g_tgRecords.alignDamageWildBeasts = FindRecordExact(g_alignments, "Aligned_DamageWildBeasts");
        g_tgRecords.keyCharAttack = FindRecordExact(g_audioHookKeys, "CharacterAttack");
        g_tgRecords.keyCharAlert = FindRecordExact(g_audioHookKeys, "CharacterAlertnessChanged");
        g_tgRecords.keyCbtBehav = FindRecordExact(g_audioHookKeys, "CombatBehaviorStateChanged");
        g_tgRecords.keyEnemyAtkStart = FindRecordExact(g_audioHookKeys, "EnemyAttackStarted");
        g_voiceKeyCache.clear();
        for (const auto& item : g_audioHookKeys)
        {
            if (!item.value || item.name.empty()) continue;
            std::string lo = item.name;
            for (char& ch : lo) ch = static_cast<char>(std::tolower(static_cast<unsigned char>(ch)));
            if (lo.rfind("dx_", 0) == 0 || lo.rfind("vo_", 0) == 0 || lo.rfind("dlg_", 0) == 0 ||
                lo.rfind("speech", 0) == 0 || lo.find("_vo_") != std::string::npos ||
                lo.find("taunt") != std::string::npos || lo.find("callout") != std::string::npos ||
                lo.find("playcombatdialog") != std::string::npos ||
                lo.find("topicgroup_") != std::string::npos ||
                lo.find("pr_dialog_") != std::string::npos ||
                lo.find("pr_ps_") != std::string::npos)
            {
                g_voiceKeyCache.push_back(item.value);
            }
        }
        std::sort(g_voiceKeyCache.begin(), g_voiceKeyCache.end());
        g_voiceKeyCache.erase(std::unique(g_voiceKeyCache.begin(), g_voiceKeyCache.end()), g_voiceKeyCache.end());
        g_helmHammerDyn.Reset(g_tgRecords.equipHelmHammer, g_tgRecords.dynBundleHelmHammer);
        g_sauronMaceDyn.Reset(g_tgRecords.equipSauronMace, g_tgRecords.dynBundleSauronMace);

        const char* kBossCharTypeNames[] = {
            "AI_Balrog",
            "AI_Nazgul",
        };
        for (const char* tname : kBossCharTypeNames)
        {
            const Address trec = FindRecordExact(g_combatCharTypes, tname);
            if (trec && !ContainsPtrRaw(g_tgRecords.whitelistedBossCharTypes, trec))
                g_tgRecords.whitelistedBossCharTypes.push_back(trec);
        }

        auto fnGetBundle = ResolveFn<void*(__fastcall*)(void*)>(Rva::GetCharacterBundle);
        const char* kBossModelNames[] = {
            "Balrog",
            "Balrog_C2010_DD",
            "Sauron",
            "Sauron_WarForm",
            "Sauron_FairForm",
            "WitchKing",
            "WitchKing_Boss",
            "Nazgul_Isildur",
            "Nazgul_Twin_1",
            "Nazgul_Twin_2",
            "Nazgul_ArPharazon",
            "Nazgul_Hammerhand",
            "Gondorian_Baranor",
            "Gondorian_Idril",
            "Gondorian_Castamir",
        };
        for (const char* mname : kBossModelNames)
        {
            const Address mrec = FindRecordExact(g_classes, mname);
            if (!mrec)
                continue;
            g_tgRecords.whitelistedBossModels.push_back(mrec);
            if (fnGetBundle)
            {
                const Address brec = reinterpret_cast<Address>(fnGetBundle(reinterpret_cast<void*>(mrec)));
                if (brec && !ContainsPtrRaw(g_tgRecords.whitelistedBossBundles, brec))
                    g_tgRecords.whitelistedBossBundles.push_back(brec);
                if (mrec == g_tgRecords.charBalrog)
                    g_tgRecords.bundleBalrog = brec;
                if (mrec == g_tgRecords.charWitchKing)
                    g_tgRecords.bundleWitchKing = brec;
                if (mrec == g_tgRecords.charIsildur)
                    g_tgRecords.bundleIsildur = brec;
                if (mrec == g_tgRecords.charTwin1 || mrec == g_tgRecords.charTwin2)
                    g_tgRecords.bundleSisters = brec;
                if (mrec == g_tgRecords.charSuladan)
                    g_tgRecords.bundleSuladan = brec;
                if (mrec == g_tgRecords.charHelm)
                    g_tgRecords.bundleHelm = brec;
                if (mrec == g_tgRecords.charSauronWar)
                    g_tgRecords.bundleSauronWar = brec;
                if (mrec == g_tgRecords.charAnnatar)
                    g_tgRecords.bundleAnnatar = brec;
                if (mrec == g_tgRecords.charBaranor)
                    g_tgRecords.bundleBaranor = brec;
                if (mrec == g_tgRecords.charIdril)
                    g_tgRecords.bundleIdril = brec;
                if (mrec == g_tgRecords.charCastamir)
                    g_tgRecords.bundleCastamir = brec;
            }
        }

        const char* kImmunityNames[] = {
            "Picker_Resist_Combat_Immune",
            "Picker_Resist_Stealth_Immune",
            "Picker_Resist_Ranged_Immune",
            "Picker_Resist_Fire_Immune",
            "Picker_Resist_Beast_Immune",
            "Picker_Resist_Poison_Immune",
            "Picker_Resist_Frost_Immune",
            "Picker_Resist_Curse_Immune",
        };
        for (const char* pname : kImmunityNames)
        {
            Address rec = FindRecordExact(g_traitPickers, pname);
            if (rec)
                g_tgRecords.immunityPickers.push_back(rec);
        }

        const bool baseReady = g_tgRecords.roleEmpty &&
            g_tgRecords.rarityLegendary && g_tgRecords.pickerLegendary &&
            g_tgRecords.immunityPickers.size() == 8;
        g_tgRecords.tarGorothReady = baseReady && g_tgRecords.charBalrog &&
            g_tgRecords.treeBalrog && g_tgRecords.persSilent;
        g_tgRecords.witchKingReady = baseReady && g_tgRecords.charWitchKing &&
            g_tgRecords.treeWitchKing && g_tgRecords.persWitchKing;
        g_tgRecords.isildurReady = baseReady && g_tgRecords.charIsildur &&
            g_tgRecords.treeIsildur && g_tgRecords.persIsildur;
        g_tgRecords.sistersReady = baseReady && g_tgRecords.charTwin1 && g_tgRecords.charTwin2 &&
            g_tgRecords.treeSisters && g_tgRecords.persSisters && g_tgRecords.roleSisters && g_tgRecords.pickerTwinMount;
        g_tgRecords.suladanReady = baseReady && g_tgRecords.charSuladan &&
            g_tgRecords.treeSuladan && g_tgRecords.persSuladan;
        g_tgRecords.helmReady = baseReady && g_tgRecords.charHelm &&
            g_tgRecords.treeHelm && g_tgRecords.persHelm;
        g_tgRecords.sauronWarReady = baseReady && g_tgRecords.charSauronWar &&
            g_tgRecords.treeSauronWar && g_tgRecords.persSauronWar;
        g_tgRecords.annatarReady = baseReady && g_tgRecords.charAnnatar &&
            g_tgRecords.treeAnnatar && g_tgRecords.persAnnatar;
        g_tgRecords.baranorReady = baseReady && g_tgRecords.charBaranor &&
            g_tgRecords.treeBaranor && g_tgRecords.persBaranor;
        g_tgRecords.idrilReady = baseReady && g_tgRecords.charIdril &&
            g_tgRecords.treeIdril && g_tgRecords.persIdril;
        g_tgRecords.castamirReady = baseReady && g_tgRecords.charCastamir &&
            g_tgRecords.treeCastamir && g_tgRecords.persCastamir;
        g_tgRecords.ready = g_tgRecords.tarGorothReady;

        g_fastBossBundleCount = 0;
        for (Address b : g_tgRecords.whitelistedBossBundles)
        {
            if (b && g_fastBossBundleCount < g_fastBossBundles.size())
                g_fastBossBundles[g_fastBossBundleCount++] = b;
        }
        g_fastBossModelCount = 0;
        for (Address m : g_tgRecords.whitelistedBossModels)
        {
            if (m && g_fastBossModelCount < g_fastBossModels.size())
                g_fastBossModels[g_fastBossModelCount++] = m;
        }
        g_fastFriendlyAlignCount = 0;
        const char* kFriendlyAlignNames[] = {
            "PlayerFollower",
            "PlayerFollower_Beast",
            "BuddyFollower",
            "BuddyFollower_Beast",
            "WraithInfight",
            "WraithInfight_Beast",
            "Branded",
            "GP_PlayerBuddyAI",
            "Aligned_AllFriendly",
            "Player",
            "PlayerFactionAligned_All",
        };
        for (const char* aname : kFriendlyAlignNames)
        {
            const Address arec = FindRecordExact(g_alignments, aname);
            if (arec && g_fastFriendlyAlignCount < g_fastFriendlyAligns.size())
                g_fastFriendlyAligns[g_fastFriendlyAlignCount++] = arec;
        }
        g_weaponsPreloadDone.store(false, std::memory_order_release);
        g_bundlePreloadDone.store(false, std::memory_order_release);
        g_preloadAttempts.store(0, std::memory_order_release);
    }

    bool ValidateTargetForMutation(Address fm, bool allowOverlordUnsafe, std::string& errorOut, bool& isCaptainRowOut)
    {
        isCaptainRowOut = false;
        if (!fm || !IsReadable(fm, 0x528))
        {
            errorOut = "Captain memory is inaccessible. Recapture with Details open.";
            return false;
        }

        Address factionRec = 0, spawnedChar = 0, presetRec = 0, mockMember = 0, rowRec = 0;
        if (!Read(fm + FmOffset::FactionRecord, factionRec) || !factionRec)
        {
            errorOut = "Target has no valid Faction/Definition.";
            return false;
        }
        if (!Read(fm + FmOffset::SpawnedChar, spawnedChar) || spawnedChar != 0)
        {
            errorOut = "Captain is currently spawned in the world. Use in Army screen while despawned.";
            return false;
        }
        if (!Read(fm + FmOffset::PresetRecord, presetRec) || presetRec != 0)
        {
            errorOut = "Story/mission captain (preset != 0); blocked for safety.";
            return false;
        }
        if (!Read(fm + FmOffset::MockMember, mockMember) || mockMember != 0)
        {
            errorOut = "Captain has an active mock_member (dead/pending duel); blocked for safety.";
            return false;
        }

        auto fnGetFlagBit = ResolveFn<bool(__fastcall*)(void*, std::uint32_t)>(Rva::GetFlagBit);
        if (fnGetFlagBit && fnGetFlagBit(reinterpret_cast<void*>(fm), 2))
        {
            errorOut = "Selected captain is dead.";
            return false;
        }

        if (Read(fm + FmOffset::FactionRow, rowRec) && rowRec)
        {
            const std::string rowName = ReadRecordName(rowRec);
            const bool isOverlord = ContainsInsensitive(rowName, "overlord");
            isCaptainRowOut = ContainsInsensitive(rowName, "captain");
            if (isOverlord && !allowOverlordUnsafe)
            {
                errorOut = "Blocked: target is Overlord. Never set Bosses as online Overlords!";
                return false;
            }
        }
        return true;
    }

    void ClearAllTraitSlots(Address fm)
    {
        auto fnDeactivate = ResolveFn<bool(__fastcall*)(void*, void*)>(Rva::DeactivateTraitSlot);
        auto fnErase = ResolveFn<bool(__fastcall*)(void*, std::uint32_t)>(Rva::EraseTraitSlot);
        if (!fnDeactivate || !fnErase)
            return;

        Address begin = 0, end = 0;
        if (!Read(fm + FmOffset::TraitSlotsBegin, begin) || !Read(fm + FmOffset::TraitSlotsEnd, end) || !begin || end < begin)
            return;

        const std::size_t count = (end - begin) / sizeof(TraitSlot);
        if (count > 256)
            return;

        for (std::size_t idx = count; idx-- > 0;)
        {
            TraitSlot slot{};
            if (!Read(begin + idx * sizeof(TraitSlot), slot))
                continue;
            if (slot.resolvedTrait)
                fnDeactivate(reinterpret_cast<void*>(fm), reinterpret_cast<void*>(slot.resolvedTrait));
            fnErase(reinterpret_cast<void*>(fm + FmOffset::TraitSlotsBegin), static_cast<std::uint32_t>(idx));
        }
    }

    void RefreshArmyUI(Address fm)
    {
        const Address base = g_gameBase.load();
        if (!base)
            return;
        auto fnGetCtx = ResolveFn<void*(__fastcall*)(void*, void*)>(Rva::GetArmyContext);
        auto fnRefresh = ResolveFn<void(__fastcall*)(void*, void*)>(Rva::RefreshArmySummaries);
        if (!fnGetCtx || !fnRefresh)
            return;

        Address gm = 0, fs = 0, factionRec = 0;
        if (!Read(base + Rva::GlobalGameManagerPtr, gm) || !gm)
            return;
        if (!Read(gm + 0x6C68, fs) || !fs)
            return;
        if (!Read(fm + FmOffset::FactionRecord, factionRec) || !factionRec)
            return;

        void* ctx = fnGetCtx(reinterpret_cast<void*>(fs + 0x98), reinterpret_cast<void*>(factionRec));
        if (!ctx || !IsReadable(reinterpret_cast<Address>(ctx) + 0x30, sizeof(Address)))
            return;
        Address summaryCont = 0;
        if (Read(reinterpret_cast<Address>(ctx) + 0x30, summaryCont) && summaryCont)
            fnRefresh(ctx, reinterpret_cast<void*>(summaryCont));
    }

    bool ApplyFullBossRecipe(
        Address fm,
        Address characterRec,
        Address combatTreeRec,
        Address personalityRec,
        Address roleRec,
        Address tribeRec,
        Address rarityRec,
        std::uint32_t nameHash,
        const std::vector<Address>& pickers,
        bool makeFollower,
        bool makeBodyguard,
        bool isCaptainRow)
    {
        auto fnSetFlagBit = ResolveFn<void(__fastcall*)(void*, std::uint32_t, bool)>(Rva::SetFlagBit);
        auto fnGetFlagBit = ResolveFn<bool(__fastcall*)(void*, std::uint32_t)>(Rva::GetFlagBit);
        auto fnRebuildDirect = ResolveFn<void(__fastcall*)(void*)>(Rva::RebuildDirect);
        auto fnSetPersonality = ResolveFn<void(__fastcall*)(void*, void*)>(Rva::SetPersonality);
        auto fnSetRoleCore = ResolveFn<void(__fastcall*)(void*, void*)>(Rva::SetRoleCore);
        auto fnSetName = ResolveFn<void(__fastcall*)(void*, std::uint32_t)>(Rva::SetName);
        auto fnAddPicker = ResolveFn<bool(__fastcall*)(void*, void*)>(Rva::AddTraitPicker);
        auto fnUpdateTraits = ResolveFn<void(__fastcall*)(void*, std::uint8_t)>(Rva::UpdateTraits);
        auto fnSetFollower = ResolveFn<void(__fastcall*)(void*, bool)>(Rva::SetIsPlayerFollower);
        auto fnSetBodyguard = ResolveFn<bool(__fastcall*)(void*, std::uint32_t)>(Rva::SetPlayerBodyguard);
        auto fnClearBgSlot = ResolveFn<void(__fastcall*)(void*, void*, std::uint32_t)>(Rva::ClearBodyguardInSlot);
        auto fnGetBgSlot = ResolveFn<std::int32_t(__fastcall*)(void*)>(Rva::GetBodyguardSlot);
        auto fnIsBgEligible = ResolveFn<bool(__fastcall*)(void*)>(Rva::IsBodyguardEligible);

        if (!fnSetFlagBit || !fnGetFlagBit || !fnRebuildDirect || !fnSetPersonality ||
            !fnSetRoleCore || !fnSetName || !fnAddPicker || !fnUpdateTraits || !fnSetFollower)
        {
            return false;
        }

        std::uint64_t beforeFlags = 0;
        Read(fm + FmOffset::Flags, beforeFlags);
        const std::int32_t beforeBgSlot = fnGetBgSlot ? fnGetBgSlot(reinterpret_cast<void*>(fm)) : -1;
        const bool beforeBit29 = fnGetFlagBit(reinterpret_cast<void*>(fm), 29);

        const bool hadDisableBit = fnGetFlagBit(reinterpret_cast<void*>(fm), 38);
        if (hadDisableBit)
            fnSetFlagBit(reinterpret_cast<void*>(fm), 38, false);

        // Ensure mock_member (+0x2E0) is clean so GetMemberTitleKey reads FM+0x318 directly
        WriteProtected<Address>(fm + FmOffset::MockMember, 0);

        if (!WriteProtected(fm + FmOffset::CharacterRecord, characterRec))
            return false;
        if (!WriteProtected(fm + FmOffset::CombatTreeRecord, combatTreeRec))
            return false;
        if (rarityRec)
            WriteProtected(fm + FmOffset::RarityRecord, rarityRec);
        if (tribeRec)
            WriteProtected(fm + FmOffset::TribeRecord, tribeRec);

        // Apply final personality, empty orc role, follower flag, and traits BEFORE RebuildDirect
        // so old Orc Role/Personality slots (layer 4/5) do not block CombatTree (layer 2) whip items in 0x61C224.
        if (personalityRec)
            fnSetPersonality(reinterpret_cast<void*>(fm), reinterpret_cast<void*>(personalityRec));
        if (roleRec)
            fnSetRoleCore(reinterpret_cast<void*>(fm), reinterpret_cast<void*>(roleRec));
        // Clear previous role (FM+0x320) saved by SetRoleCore (0x1BC6487) so old Orc suffix never leaks on Fight Pit plaque
        WriteProtected<Address>(fm + FmOffset::PrevRoleRecord, 0);
        if (nameHash != 0)
            fnSetName(reinterpret_cast<void*>(fm), nameHash);

        ClearAllTraitSlots(fm);
        for (Address picker : pickers)
        {
            if (picker)
                fnAddPicker(reinterpret_cast<void*>(fm), reinterpret_cast<void*>(picker));
        }
        fnUpdateTraits(reinterpret_cast<void*>(fm), 0);

        if (makeFollower || makeBodyguard)
            fnSetFollower(reinterpret_cast<void*>(fm), true);

        // Clear leftover Orc ArmorSet slots (6, 8..22) BEFORE RebuildDirect so 0x4C6800 does not attach Uruk arms/shoulders
        ClearResidualBossSmcSlots(fm, "ApplyFullBossRecipe");

        // Now rebuild SMCStorage (+0x2D8) & inventory (+0x50) seeing final CombatTree & clean Role
        fnRebuildDirect(reinterpret_cast<void*>(fm));
        InspectAndEnsureBossInventory(fm, "ApplyFullBossRecipe", true);

        Address factionEvent = 0;
        Read(fm + FmOffset::FactionEvent, factionEvent);
        const bool isDead = fnGetFlagBit(reinterpret_cast<void*>(fm), 2);
        const bool isFollowerNow = fnGetFlagBit(reinterpret_cast<void*>(fm), 27);
        bool eligibleBefore = fnIsBgEligible ? fnIsBgEligible(reinterpret_cast<void*>(fm)) : false;
        bool eligible = eligibleBefore;
        bool clearedSlot = false;

        bool bgOk = false;
        std::int32_t bgSlot = fnGetBgSlot ? fnGetBgSlot(reinterpret_cast<void*>(fm)) : -1;
        if (makeBodyguard && isCaptainRow && fnSetBodyguard && fnGetBgSlot)
        {
            // Clear stale bit 29 / slot bits 48..50 so SetPlayerBodyguard won't early-exit at 0xF88B0A
            fnSetFlagBit(reinterpret_cast<void*>(fm), 29, false);
            fnSetFlagBit(reinterpret_cast<void*>(fm), 48, false);
            fnSetFlagBit(reinterpret_cast<void*>(fm), 49, false);
            fnSetFlagBit(reinterpret_cast<void*>(fm), 50, false);

            eligible = fnIsBgEligible ? fnIsBgEligible(reinterpret_cast<void*>(fm)) : false;
            if (!eligible && !isDead && isFollowerNow && fnClearBgSlot)
            {
                const Address base = g_gameBase.load();
                Address gm = 0, fs = 0, factionRec = 0;
                if (base && Read(base + Rva::GlobalGameManagerPtr, gm) && gm &&
                    Read(gm + 0x6C68, fs) && fs &&
                    Read(fm + FmOffset::FactionRecord, factionRec) && factionRec)
                {
                    // Native ClearBodyguardInSlot (0xF63620) takes fs (NOT fs + 0x98), verified at 0xD5E7DE & 0xD6E811
                    fnClearBgSlot(reinterpret_cast<void*>(fs), reinterpret_cast<void*>(factionRec), 0);
                    clearedSlot = true;
                    eligible = fnIsBgEligible ? fnIsBgEligible(reinterpret_cast<void*>(fm)) : false;
                }
            }

            if (eligible)
                bgOk = fnSetBodyguard(reinterpret_cast<void*>(fm), 0);
            bgSlot = fnGetBgSlot(reinterpret_cast<void*>(fm));
        }

        // Diagnose individual checks in IsBodyguardEligible (0x1BBBEBC) if still ineligible
        bool rowOk = false, capOk = false, inEvt = false, evtAllows = true;
        auto fnFindInEvt = ResolveFn<void*(__fastcall*)(void*, void*)>(Rva::FindFmInEvent);
        auto fnEvtAllow = ResolveFn<bool(__fastcall*)()>(Rva::EventAllowsBodyguard);
        auto fnGetRowData = ResolveFn<void*(__fastcall*)(void*)>(Rva::GetRowData);
        auto fnCanRow = ResolveFn<bool(__fastcall*)(void*)>(Rva::CanRowBeBodyguard);
        auto fnCheckCap = ResolveFn<bool(__fastcall*)(void*, void*)>(Rva::CheckBodyguardCap);
        Address rowPtr = 0, facRec = 0, gm = 0, fs = 0;
        if (factionEvent && fnFindInEvt)
        {
            void* evtPart = fnFindInEvt(reinterpret_cast<void*>(factionEvent), reinterpret_cast<void*>(fm));
            inEvt = (evtPart != nullptr);
            if (inEvt && fnEvtAllow)
                evtAllows = fnEvtAllow();
        }
        if (Read(fm + FmOffset::FactionRow, rowPtr) && rowPtr && fnGetRowData && fnCanRow)
        {
            if (void* rdata = fnGetRowData(reinterpret_cast<void*>(rowPtr)))
                rowOk = fnCanRow(rdata);
        }
        const Address baseAddr = g_gameBase.load();
        if (baseAddr && Read(baseAddr + Rva::GlobalGameManagerPtr, gm) && gm &&
            Read(gm + 0x6C68, fs) && fs && Read(fm + FmOffset::FactionRecord, facRec) && facRec && fnCheckCap)
        {
            capOk = fnCheckCap(reinterpret_cast<void*>(fs), reinterpret_cast<void*>(facRec));
        }

        std::uint64_t afterFlags = 0;
        Read(fm + FmOffset::Flags, afterFlags);
        CF_LOG_VERBOSE(
            "Captain Forms: ApplyFullBossRecipe fm=0x%llx flags=0x%llx->0x%llx dead=%d fol=%d evt=0x%llx(in=%d,allow=%d) rowOk=%d capOk=%d clr=%d elig=%d->%d ok=%d slot=%d->%d b29=%d",
            static_cast<unsigned long long>(fm),
            static_cast<unsigned long long>(beforeFlags),
            static_cast<unsigned long long>(afterFlags),
            isDead ? 1 : 0,
            isFollowerNow ? 1 : 0,
            static_cast<unsigned long long>(factionEvent),
            inEvt ? 1 : 0,
            evtAllows ? 1 : 0,
            rowOk ? 1 : 0,
            capOk ? 1 : 0,
            clearedSlot ? 1 : 0,
            eligibleBefore ? 1 : 0,
            eligible ? 1 : 0,
            bgOk ? 1 : 0,
            beforeBgSlot,
            bgSlot,
            beforeBit29 ? 1 : 0);

        RefreshArmyUI(fm);
        return true;
    }

    void Initialize()
    {
        HMODULE game = nullptr;
        Settings::ReadSettings();
        ModLoader::LogAPI::GetSingleton()->Log("Captain Forms v0.14.20 carregado (hotkey=%s); aguardando o jogo.", Settings::GetHotkeyLabel());
        ModLoader::MenuAPI::GetSingleton()->RegisterMenuEntry(Menu::ShowSettings, Settings::SetDefaultSettings, Settings::SaveSettings, "Captains");
        ModLoader::MenuAPI::GetSingleton()->RegisterDrawCallEntry(Menu::DrawOverlay);

        while (g_running && !(game = GetModuleHandleA("ShadowOfWar.exe")))
            Sleep(500);
        if (!g_running)
            return;
        g_gameBase = reinterpret_cast<Address>(game);
        {
            Address imgEnd = reinterpret_cast<Address>(game) + 0x4000000ULL;
            auto* dos = reinterpret_cast<IMAGE_DOS_HEADER*>(game);
            if (dos && dos->e_magic == IMAGE_DOS_SIGNATURE)
            {
                auto* nt = reinterpret_cast<IMAGE_NT_HEADERS64*>(reinterpret_cast<std::uint8_t*>(game) + dos->e_lfanew);
                if (nt && nt->Signature == IMAGE_NT_SIGNATURE)
                    imgEnd = reinterpret_cast<Address>(game) + nt->OptionalHeader.SizeOfImage;
            }
            g_gameImageEnd.store(imgEnd, std::memory_order_release);
        }

        while (g_running && !g_hookInstalled)
        {
            InstallCaptainPointerHook(game);
            if (!g_hookInstalled)
                Sleep(1000);
        }

        Address database = 0;
        while (g_running && !database)
        {
            database = FindGameDatabase(game);
            if (!database)
            {
                g_status = "Waiting for game database.";
                Sleep(1000);
            }
        }
        if (!g_running)
            return;

        while (g_running && !ReadCatalog(database, "Character/Models", g_classes))
        {
            g_status = "Waiting for Character/Models list to become available.";
            Sleep(1000);
        }
        while (g_running && (
            !ReadCatalog(database, "Model", g_models) ||
            !ReadCatalog(database, "Model/SimpleModelPieces", g_modelPieces) ||
            !ReadCatalog(database, "Model/SimpleModelHeads", g_modelHeads) ||
            !ReadCatalog(database, "Inventory/Items", g_items) ||
            !ReadCatalog(database, "Inventory/EquippedWeaponData", g_weaponData) ||
            !ReadCatalog(database, "Combat/Tree", g_combatTrees) ||
            !ReadCatalog(database, "Faction/Personalities", g_personalities) ||
            !ReadCatalog(database, "Faction/Roles/Definitions", g_roles) ||
            !ReadCatalog(database, "Faction/Tribes/Definitions", g_tribes) ||
            !ReadCatalog(database, "Faction/Traits/MarkerRarity", g_rarities) ||
            !ReadCatalog(database, "Faction/Traits/Picker", g_traitPickers)))
        {
            g_status = "Carregando catalogos de modelos, traits e IA.";
            Sleep(1000);
        }

        if (!g_running)
            return;

        ReadCatalog(database, "Inventory/ArmorData", g_armorData);
        ReadCatalog(database, "DynamicResource/BundleDefinition", g_dynBundles);
        ReadCatalog(database, "Combat/CharacterType", g_combatCharTypes);
        ReadCatalog(database, "AI/CharacterTypes", g_aiCharTypes);
        ReadCatalog(database, "Character/Alignments", g_alignments);
        ReadCatalog(database, "AI/Templates", g_aiTemplates);
        g_voiceCatMatchedName.clear();
        g_dlgCatMatchedName.clear();
        g_audioCatSample.clear();
        ReadCatalogNormalized(database, "audiohooks/keys", g_audioHookKeys, &g_voiceCatMatchedName, &g_audioCatSample);
        ReadCatalogNormalized(database, "audiohooks/dialogevents", g_dialogEvents, &g_dlgCatMatchedName, nullptr);
        ResolveTarGorothRecords();
        Mod::SyncVoiceMuteFlags();
        InstallRuntimeHooks();
        if (g_tgRecords.tarGorothReady && g_tgRecords.witchKingReady && g_tgRecords.isildurReady && g_tgRecords.sistersReady && g_tgRecords.suladanReady && g_tgRecords.helmReady && g_tgRecords.sauronWarReady && g_tgRecords.annatarReady && g_tgRecords.baranorReady && g_tgRecords.idrilReady && g_tgRecords.castamirReady)
            g_status = "Ready! Choose Tar-Goroth, Witch-king, Isildur, Sisters, Suladan, Helm, Sauron (War Form), Annatar, Baranor, Idril or Castamir and convert.";
        else if (g_tgRecords.tarGorothReady || g_tgRecords.witchKingReady || g_tgRecords.isildurReady || g_tgRecords.sistersReady || g_tgRecords.suladanReady || g_tgRecords.helmReady || g_tgRecords.sauronWarReady || g_tgRecords.annatarReady || g_tgRecords.baranorReady || g_tgRecords.idrilReady || g_tgRecords.castamirReady)
            g_status = "Partially ready! Check the loaded records.";
        else
            g_status = "Catalogs loaded, but Boss records were not found.";

        CF_LOG_VERBOSE(
            "Captain Forms v0.14.20: VoiceKeys[BG=0x%llx WK=0x%llx IS=0x%llx SIS=0x%llx SUL=0x%llx HM=0x%llx SRN=0x%llx ANN=0x%llx BAR=0x%llx +4dx=0x%llx/0x%llx/0x%llx/0x%llx] cat='%s' count=%zu",
            static_cast<unsigned long long>(g_tgRecords.bossVoiceKeys[0]),
            static_cast<unsigned long long>(g_tgRecords.bossVoiceKeys[1]),
            static_cast<unsigned long long>(g_tgRecords.bossVoiceKeys[2]),
            static_cast<unsigned long long>(g_tgRecords.bossVoiceKeys[3]),
            static_cast<unsigned long long>(g_tgRecords.bossVoiceKeys[4]),
            static_cast<unsigned long long>(g_tgRecords.bossVoiceKeys[5]),
            static_cast<unsigned long long>(g_tgRecords.bossVoiceKeys[10]),
            static_cast<unsigned long long>(g_tgRecords.bossVoiceKeys[11]),
            static_cast<unsigned long long>(g_tgRecords.bossVoiceKeys[12]),
            static_cast<unsigned long long>(g_tgRecords.bossVoiceKeys[6]),
            static_cast<unsigned long long>(g_tgRecords.bossVoiceKeys[7]),
            static_cast<unsigned long long>(g_tgRecords.bossVoiceKeys[8]),
            static_cast<unsigned long long>(g_tgRecords.bossVoiceKeys[9]),
            g_voiceCatMatchedName.c_str(),
            g_audioHookKeys.size());
        CF_LOG_VERBOSE(
            "Captain Forms v0.14.20: DlgCat='%s' total=%zu bossDlg=%zu shwdn[WK=%zu IS=%zu SUL=%zu HM=%zu SIS=%zu BG=%zu SRN=%zu ANN=%zu BAR=%zu] MuteAll=%d | Aligns[PFB=0x%llx BFB=0x%llx DA=0x%llx DB=0x%llx DC=0x%llx] FBType=0x%llx",
            g_dlgCatMatchedName.c_str(),
            g_dialogEvents.size(),
            g_bossDlgEvents.size(),
            g_wkShowdownDlgCount,
            g_isildurShowdownDlgCount,
            g_suladanShowdownDlgCount,
            g_helmShowdownDlgCount,
            g_sistersShowdownDlgCount,
            g_balrogShowdownDlgCount,
            g_sauronShowdownDlgCount,
            g_annatarShowdownDlgCount,
            g_baranorShowdownDlgCount,
            Settings::muteAllBossVoices ? 1 : 0,
            static_cast<unsigned long long>(g_tgRecords.alignPlayerFollowerBeast),
            static_cast<unsigned long long>(g_tgRecords.alignBuddyFollowerBeast),
            static_cast<unsigned long long>(g_tgRecords.alignDuelistA),
            static_cast<unsigned long long>(g_tgRecords.alignDuelistB),
            static_cast<unsigned long long>(g_tgRecords.alignDuelistC),
            static_cast<unsigned long long>(g_tgRecords.charTypeFellBeast));
        CF_LOG_VERBOSE(
            "Captain Forms v0.14.20: [SAURON-WF] ready=%d char=0x%llx tree=0x%llx bundle=0x%llx equipMace=0x%llx dynMace=0x%llx itemMace=0x%llx itemIAm=0x%llx pers=0x%llx role=0x%llx tribe=0x%llx",
            g_tgRecords.sauronWarReady ? 1 : 0,
            static_cast<unsigned long long>(g_tgRecords.charSauronWar),
            static_cast<unsigned long long>(g_tgRecords.treeSauronWar),
            static_cast<unsigned long long>(g_tgRecords.bundleSauronWar),
            static_cast<unsigned long long>(g_tgRecords.equipSauronMace),
            static_cast<unsigned long long>(g_tgRecords.dynBundleSauronMace),
            static_cast<unsigned long long>(g_tgRecords.itemSauronMace),
            static_cast<unsigned long long>(g_tgRecords.itemIAmSauronWar),
            static_cast<unsigned long long>(g_tgRecords.persSauronWar),
            static_cast<unsigned long long>(g_tgRecords.roleSauronWar),
            static_cast<unsigned long long>(g_tgRecords.tribeSauron));
        CF_LOG_VERBOSE(
            "Captain Forms v0.14.20: [ANNATAR] ready=%d char=0x%llx tree=0x%llx bundle=0x%llx itemSword=0x%llx itemHair=0x%llx equipSword=0x%llx armorHair=0x%llx itemIAm=0x%llx pers=0x%llx role=0x%llx tribe=0x%llx",
            g_tgRecords.annatarReady ? 1 : 0,
            static_cast<unsigned long long>(g_tgRecords.charAnnatar),
            static_cast<unsigned long long>(g_tgRecords.treeAnnatar),
            static_cast<unsigned long long>(g_tgRecords.bundleAnnatar),
            static_cast<unsigned long long>(g_tgRecords.itemAnnatarSword),
            static_cast<unsigned long long>(g_tgRecords.itemAnnatarHair),
            static_cast<unsigned long long>(g_tgRecords.equipAnnatarSword),
            static_cast<unsigned long long>(g_tgRecords.armorAnnatarHair),
            static_cast<unsigned long long>(g_tgRecords.itemIAmAnnatar),
            static_cast<unsigned long long>(g_tgRecords.persAnnatar),
            static_cast<unsigned long long>(g_tgRecords.roleAnnatar),
            static_cast<unsigned long long>(g_tgRecords.tribeSauron));
        CF_LOG_VERBOSE(
            "Captain Forms v0.14.20: [BARANOR] ready=%d char=0x%llx cType=0x%llx aiCType=0x%llx tree=0x%llx bundle=0x%llx itemSword=0x%llx extra=%zu pers=0x%llx role=0x%llx tribe=0x%llx",
            g_tgRecords.baranorReady ? 1 : 0,
            static_cast<unsigned long long>(g_tgRecords.charBaranor),
            static_cast<unsigned long long>(g_tgRecords.charTypeBaranor),
            static_cast<unsigned long long>(g_tgRecords.aiCharTypeBaranor),
            static_cast<unsigned long long>(g_tgRecords.treeBaranor),
            static_cast<unsigned long long>(g_tgRecords.bundleBaranor),
            static_cast<unsigned long long>(g_tgRecords.itemBaranorSword),
            g_tgRecords.baranorExtraItemCount,
            static_cast<unsigned long long>(g_tgRecords.persBaranor),
            static_cast<unsigned long long>(g_tgRecords.roleBaranor),
            static_cast<unsigned long long>(g_tgRecords.tribeGondor));
        CF_LOG_VERBOSE(
            "Captain Forms v0.14.20: [CASTAMIR] ready=%d char=0x%llx tree=0x%llx bundle=0x%llx itemSword=0x%llx extra=%zu pers=0x%llx role=0x%llx tribe=0x%llx voKey=0x%llx",
            g_tgRecords.castamirReady ? 1 : 0,
            static_cast<unsigned long long>(g_tgRecords.charCastamir),
            static_cast<unsigned long long>(g_tgRecords.treeCastamir),
            static_cast<unsigned long long>(g_tgRecords.bundleCastamir),
            static_cast<unsigned long long>(g_tgRecords.itemCastamirSword),
            g_tgRecords.castamirExtraItemCount,
            static_cast<unsigned long long>(g_tgRecords.persCastamir),
            static_cast<unsigned long long>(g_tgRecords.roleCastamir),
            static_cast<unsigned long long>(g_tgRecords.tribeGondor),
            static_cast<unsigned long long>(g_tgRecords.bossVoiceKeys[14]));
        ModLoader::LogAPI::GetSingleton()->Log(
            "Captain Forms v0.14.20: %s (TG=%d WK=%d IS=%d SIS=%d SUL=%d HM=%d SRNWF=%d ANN=%d BAR=%d IDR=%d CAS=%d Imm=%zu)",
            g_status.c_str(),
            g_tgRecords.tarGorothReady ? 1 : 0,
            g_tgRecords.witchKingReady ? 1 : 0,
            g_tgRecords.isildurReady ? 1 : 0,
            g_tgRecords.sistersReady ? 1 : 0,
            g_tgRecords.suladanReady ? 1 : 0,
            g_tgRecords.helmReady ? 1 : 0,
            g_tgRecords.sauronWarReady ? 1 : 0,
            g_tgRecords.annatarReady ? 1 : 0,
            g_tgRecords.baranorReady ? 1 : 0,
            g_tgRecords.idrilReady ? 1 : 0,
            g_tgRecords.castamirReady ? 1 : 0,
            g_tgRecords.immunityPickers.size());
        CF_LOG_VERBOSE(
            "Captain Forms v0.14.20: Bundles BG=0x%llx/0x%llx WK=0x%llx/0x%llx IS=0x%llx/0x%llx SIS=0x%llx/0x%llx SUL=0x%llx/0x%llx HM=0x%llx/0x%llx CAS=0x%llx",
            static_cast<unsigned long long>(g_tgRecords.bundleBalrog),
            static_cast<unsigned long long>(g_tgRecords.dynBundleWhip),
            static_cast<unsigned long long>(g_tgRecords.bundleWitchKing),
            static_cast<unsigned long long>(g_tgRecords.dynBundleWkMace),
            static_cast<unsigned long long>(g_tgRecords.bundleIsildur),
            static_cast<unsigned long long>(g_tgRecords.dynBundleIsSword),
            static_cast<unsigned long long>(g_tgRecords.bundleSisters),
            static_cast<unsigned long long>(g_tgRecords.dynBundleSickleChain),
            static_cast<unsigned long long>(g_tgRecords.bundleSuladan),
            static_cast<unsigned long long>(g_tgRecords.dynBundleSulSword),
            static_cast<unsigned long long>(g_tgRecords.bundleHelm),
            static_cast<unsigned long long>(g_tgRecords.dynBundleHelmHammer),
            static_cast<unsigned long long>(g_tgRecords.bundleCastamir));
    }
}

namespace Mod
{
    void InitalizeMod()
    {
        std::thread(Initialize).detach();
    }

    void DisableMod()
    {
        Menu::Shutdown();
        g_running = false;
        g_cachedBundleMgr.store(0, std::memory_order_relaxed);
        g_balrogBundleReady.store(false, std::memory_order_relaxed);
        g_wkBundleReady.store(false, std::memory_order_relaxed);
        g_isildurBundleReady.store(false, std::memory_order_relaxed);
        g_sistersBundleReady.store(false, std::memory_order_relaxed);
        g_suladanBundleReady.store(false, std::memory_order_relaxed);
        g_helmBundleReady.store(false, std::memory_order_relaxed);
        g_sauronWarBundleReady.store(false, std::memory_order_relaxed);
        g_annatarBundleReady.store(false, std::memory_order_relaxed);
        g_baranorBundleReady.store(false, std::memory_order_relaxed);
        g_idrilBundleReady.store(false, std::memory_order_relaxed);
        g_castamirBundleReady.store(false, std::memory_order_relaxed);
        g_lastPreloadPollTick.store(0, std::memory_order_relaxed);
        g_weaponsPreloadDone.store(false, std::memory_order_relaxed);
        g_bundlePreloadDone.store(false, std::memory_order_relaxed);
        g_preloadAttempts.store(0, std::memory_order_relaxed);
        g_hasTrackedWk.store(false, std::memory_order_relaxed);
        g_hasLiveTrackedBoss.store(false, std::memory_order_relaxed);
        g_mapTransitionUntilTick.store(0, std::memory_order_relaxed);
        g_preSpawnDiagLogs.store(0, std::memory_order_relaxed);
        g_fortAssaultStartTick.store(0, std::memory_order_relaxed);
        g_siegeSummaryLoggedForMap.store(false, std::memory_order_relaxed);
        g_slotDiagDumpsForMap.store(0, std::memory_order_relaxed);
        g_postFortGameplayTicks.store(0, std::memory_order_relaxed);
        g_lastMissionPtr.store(0, std::memory_order_relaxed);
        g_puCallCount.store(0u, std::memory_order_relaxed);
        g_saCallCount.store(0u, std::memory_order_relaxed);
        g_ptCallCount.store(0u, std::memory_order_relaxed);
        g_openWorldPoLoggedForMap.store(false, std::memory_order_relaxed);
        g_poGroupMissLogged.store(false, std::memory_order_relaxed);
        g_siegeLatchedForMap.store(false, std::memory_order_relaxed);
        {
            std::lock_guard<std::mutex> lock(g_poCacheMutex);
            g_poCachedLeaders.fill({});
            g_poCachedCount.store(0, std::memory_order_relaxed);
        }
        {
            std::lock_guard<std::mutex> lock(g_wkTrackMutex);
            g_pairedTwins.fill({});
            g_pairedTwinWriteIdx = 0;
        }
        g_setMountBlockLogs.store(0, std::memory_order_relaxed);
        g_fallbackSpawnedThisMap.store(0, std::memory_order_relaxed);
        ResetCleanBossFmCache();
        g_cachedSiegeActive.store(false, std::memory_order_relaxed);
        g_forceImmediateSiegeScan.store(true, std::memory_order_relaxed);
        g_autoTpExceptLogs.store(0, std::memory_order_relaxed);
        g_fastBossBundleCount = 0;
        g_fastBossModelCount = 0;
        g_fastFriendlyAlignCount = 0;
        for (auto& slot : g_nonBgActionCache)
            slot.store(0, std::memory_order_relaxed);
        ClearAllBossTrackingAtomic();
        g_whipDyn.Reset(0, 0);
        g_wkMaceDyn.Reset(0, 0);
        g_isSwordDyn.Reset(0, 0);
        g_sickleChainDyn.Reset(0, 0);
        g_sulSwordDyn.Reset(0, 0);
        g_helmHammerDyn.Reset(0, 0);
        g_sauronMaceDyn.Reset(0, 0);
        RestoreRuntimeHooks();
        RestoreCaptainPointerHook();
    }

    bool TryReadAddressSafe(Address addr, Address& outVal)
    {
        outVal = 0;
        if (!FastPtrOk(reinterpret_cast<const void*>(addr)))
            return false;
        __try
        {
            outVal = *reinterpret_cast<const Address*>(addr);
            return true;
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            outVal = 0;
            return false;
        }
    }

    bool TryReadEntityPosSafe(Address ent, float& outX, float& outY, float& outZ)
    {
        if (!FastPtrOk(reinterpret_cast<const void*>(ent)))
            return false;
        __try
        {
            const float* p = reinterpret_cast<const float*>(ent + 0xAC);
            const float x = p[0];
            const float y = p[1];
            const float z = p[2];
            if (!std::isfinite(x) || !std::isfinite(y) || !std::isfinite(z))
                return false;
            outX = x;
            outY = y;
            outZ = z;
            return true;
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            return false;
        }
    }

    bool IsAutoTeleportEligibleTree(Address combatTree)
    {
        if (!combatTree)
            return false;
        if (g_tgRecords.treeWitchKing && combatTree == g_tgRecords.treeWitchKing)
            return true;
        if (g_tgRecords.treeIsildur && combatTree == g_tgRecords.treeIsildur)
            return true;
        if (g_tgRecords.treeSuladan && combatTree == g_tgRecords.treeSuladan)
            return true;
        if (g_tgRecords.treeHelm && combatTree == g_tgRecords.treeHelm)
            return true;
        return false;
    }

    bool TryInspectLiveBossCharSafe(
        Address ccharAddr,
        Address gameBase,
        Address gameImgEnd,
        bool fmFollowerHint,
        Address& outCombatObj,
        bool& outHasActiveAtk,
        bool& outInSyncedAct,
        Address& outVt378Rva,
        float& outX,
        float& outY,
        float& outZ,
        float outQuat[4],
        const char** outSkipReason = nullptr)
    {
        outCombatObj = 0;
        outHasActiveAtk = false;
        outInSyncedAct = false;
        outVt378Rva = 0;
        if (outSkipReason) *outSkipReason = "ptr";
        if (!FastPtrOk(reinterpret_cast<const void*>(ccharAddr)) || !gameBase)
            return false;
        __try
        {
            const Address vtable = *reinterpret_cast<const Address*>(ccharAddr);
            if (!FastPtrOk(reinterpret_cast<const void*>(vtable)))
            {
                if (outSkipReason) *outSkipReason = "vt0";
                return false;
            }
            if (gameImgEnd > gameBase && (vtable < gameBase || vtable >= gameImgEnd))
            {
                if (outSkipReason) *outSkipReason = "vtRng";
                return false;
            }
            const Address vtTp = *reinterpret_cast<const Address*>(vtable + 0x378);
            if (!FastPtrOk(reinterpret_cast<const void*>(vtTp)))
            {
                if (outSkipReason) *outSkipReason = "vtTp";
                return false;
            }
            outVt378Rva = (vtTp >= gameBase) ? (vtTp - gameBase) : vtTp;

            const std::uint8_t aiAlive = *reinterpret_cast<const std::uint8_t*>(ccharAddr + 0x2E71);
            if (aiAlive == 0)
            {
                if (outSkipReason) *outSkipReason = "aiDead";
                return false;
            }

            const std::uint8_t isFollowerByte = *reinterpret_cast<const std::uint8_t*>(ccharAddr + 0x23B8);
            const Address charAlign = *reinterpret_cast<const Address*>(ccharAddr + 0x2410);
            if (isFollowerByte == 0 && !fmFollowerHint && !IsFriendlyAlignmentFast(charAlign))
            {
                if (outSkipReason) *outSkipReason = "ally0";
                return false;
            }

            const Address combatObj = *reinterpret_cast<const Address*>(ccharAddr + 0x26A8);
            if (!FastPtrOk(reinterpret_cast<const void*>(combatObj)))
            {
                if (outSkipReason) *outSkipReason = "cObj0";
                return false;
            }

            const std::uint8_t isDead = *reinterpret_cast<const std::uint8_t*>(combatObj + 0x4A0);
            if (isDead != 0)
            {
                if (outSkipReason) *outSkipReason = "dead";
                return false;
            }

            // Real active sync-kill/grab check verified at 0x2EA7F3 -> 0x1159ED0:
            // *(combatObj + 0x260) is permanent SyncActionMgr component; byte +0x240 is active sync flag.
            const Address syncedAct = *reinterpret_cast<const Address*>(combatObj + 0x260);
            bool isRealSync = false;
            if (FastPtrOk(reinterpret_cast<const void*>(syncedAct)))
                isRealSync = (*reinterpret_cast<const std::uint8_t*>(syncedAct + 0x240) != 0);
            const Address activeAtk = *reinterpret_cast<const Address*>(combatObj + 0xE0);

            const float* p = reinterpret_cast<const float*>(ccharAddr + 0xAC);
            const float* q = reinterpret_cast<const float*>(ccharAddr + 0xB8);
            if (!std::isfinite(p[0]) || !std::isfinite(p[1]) || !std::isfinite(p[2]))
            {
                if (outSkipReason) *outSkipReason = "nan";
                return false;
            }

            outCombatObj = combatObj;
            outHasActiveAtk = (activeAtk != 0);
            outInSyncedAct = isRealSync;
            outX = p[0];
            outY = p[1];
            outZ = p[2];
            outQuat[0] = std::isfinite(q[0]) ? q[0] : 0.0f;
            outQuat[1] = std::isfinite(q[1]) ? q[1] : 0.0f;
            outQuat[2] = std::isfinite(q[2]) ? q[2] : 0.0f;
            outQuat[3] = std::isfinite(q[3]) ? q[3] : 1.0f;
            if (outSkipReason) *outSkipReason = isRealSync ? "sync" : "ok";
            return true;
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            if (outSkipReason) *outSkipReason = "exc";
            return false;
        }
    }

    __declspec(noinline) Address TryGetMountAiTemplateSafe(Address getMountTplFnAddr, Address fmAddr)
    {
        if (!getMountTplFnAddr || !FastPtrOk(reinterpret_cast<const void*>(fmAddr)))
            return 0;
        __try
        {
            using GetMountAiTplFn = void*(__fastcall*)(void* fm);
            return reinterpret_cast<Address>(reinterpret_cast<GetMountAiTplFn>(getMountTplFnAddr)(reinterpret_cast<void*>(fmAddr)));
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            return 0;
        }
    }

    __declspec(noinline) Address TrySpawnMountForRiderSafe(Address spawnMountFnAddr, Address riderEntAddr, Address mountAiTplAddr)
    {
        if (!spawnMountFnAddr ||
            !FastPtrOk(reinterpret_cast<const void*>(riderEntAddr)) ||
            !FastPtrOk(reinterpret_cast<const void*>(mountAiTplAddr)))
        {
            return 0;
        }
        __try
        {
            using SpawnMountFn = void*(__fastcall*)(void* riderEnt, void* aiTpl);
            return reinterpret_cast<Address>(reinterpret_cast<SpawnMountFn>(spawnMountFnAddr)(
                reinterpret_cast<void*>(riderEntAddr),
                reinterpret_cast<void*>(mountAiTplAddr)));
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            const DWORD excCode = GetExceptionCode();
            ModLoader::LogAPI::GetSingleton()->Log(
                "Captain Forms: Twin2FallbackExc code=0x%08lx twin1=0x%llx tpl=0x%llx",
                static_cast<unsigned long>(excCode),
                static_cast<unsigned long long>(riderEntAddr),
                static_cast<unsigned long long>(mountAiTplAddr));
            return 0;
        }
    }

    bool TryTeleportAiCharacterSafe(
        Address ccharAddr,
        Address combatObj,
        Address endActiveAtkFnAddr,
        Address aiTeleportFnAddr,
        const float pos3[3],
        const float quat4[4])
    {
        if (!FastPtrOk(reinterpret_cast<const void*>(ccharAddr)) || !aiTeleportFnAddr)
            return false;
        __try
        {
            if (endActiveAtkFnAddr && FastPtrOk(reinterpret_cast<const void*>(combatObj)))
            {
                using EndActiveAttackFn = void(__fastcall*)(void* combatComp, void* nextAtk);
                auto fnEndAtk = reinterpret_cast<EndActiveAttackFn>(endActiveAtkFnAddr);
                fnEndAtk(reinterpret_cast<void*>(combatObj), nullptr);
            }

            // Explicitly call CAICharacter::Teleport at base + 0x41B6B4 (snapNav=1, f5=1, f6=1)
            using AiTeleportDirectFn = void(__fastcall*)(
                void* cchar,
                const float* pos,
                const float* rotQuat,
                std::uint8_t snapNav,
                std::uint8_t flag5,
                std::uint8_t flag6);

            auto fnAiTeleport = reinterpret_cast<AiTeleportDirectFn>(aiTeleportFnAddr);
            fnAiTeleport(reinterpret_cast<void*>(ccharAddr), pos3, quat4, 1, 1, 1);
            return true;
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            const DWORD excCode = GetExceptionCode();
            if (g_autoTpExceptLogs.fetch_add(1, std::memory_order_relaxed) < 8)
            {
                ModLoader::LogAPI::GetSingleton()->Log(
                    "Captain Forms: AutoTpExcept code=0x%08lx ent=0x%llx",
                    static_cast<unsigned long>(excCode),
                    static_cast<unsigned long long>(ccharAddr));
            }
            return false;
        }
    }

    struct FortGroupInfoPod
    {
        Address groupRec{};
        Address groupPtr{};
    };

    struct FortSlotRawPod
    {
        Address slotRec{};
        Address p08{};
        Address p10{};
        std::uint8_t rowIdx{};
        std::uint8_t colIdx{};
        std::uint32_t fmIdx10{};
        std::uint8_t entry1C{};
    };

    struct FortSlotEvalPod
    {
        Address slotRec{};
        Address p08{};
        Address p10{};
        std::uint8_t rowIdx{};
        std::uint8_t colIdx{};
        std::uint32_t fmIdx10{};
        Address fm{};
        Address charRec{};
        Address rowRec{};
        Address spawned{};
        Address evt{};
        std::uint32_t nameHash{};
        std::uint32_t id174{};
        std::uint32_t levelRaw{};
        std::size_t poolIdx{};
        std::uint64_t flags508{};
        std::uint8_t entry1C{};
        bool res7362F4{};
        bool resBit2{};
        bool res4F66D8{};
        bool evalOk{};
    };

    __declspec(noinline) std::size_t ReadFortGroupsFromCtxPodSafe(
        Address ctxAddr,
        FortGroupInfoPod* outGroups,
        std::size_t maxGroups)
    {
        if (!ctxAddr || !outGroups || maxGroups == 0)
            return 0;
        __try
        {
            if (!FastPtrOk(reinterpret_cast<const void*>(ctxAddr)) || ((ctxAddr & 7u) != 0u))
                return 0;
            const Address gBegin = *reinterpret_cast<const Address*>(ctxAddr + 0x188);
            const Address gEnd = *reinterpret_cast<const Address*>(ctxAddr + 0x190);
            if (!FastPtrOk(reinterpret_cast<const void*>(gBegin)) ||
                !FastPtrOk(reinterpret_cast<const void*>(gEnd)) ||
                ((gBegin & 7u) != 0u) || gEnd <= gBegin)
            {
                return 0;
            }
            std::size_t count = (gEnd - gBegin) / sizeof(Address);
            if (count > maxGroups) count = maxGroups;
            std::size_t outCount = 0;
            for (std::size_t i = 0; i < count; ++i)
            {
                const Address gPtr = *reinterpret_cast<const Address*>(gBegin + i * sizeof(Address));
                if (!FastPtrOk(reinterpret_cast<const void*>(gPtr)) || ((gPtr & 7u) != 0u))
                    continue;
                const Address gRec = *reinterpret_cast<const Address*>(gPtr);
                if (!FastPtrOk(reinterpret_cast<const void*>(gRec)))
                    continue;
                outGroups[outCount++] = { gRec, gPtr };
            }
            return outCount;
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            return 0;
        }
    }

    __declspec(noinline) std::size_t ReadFortGroupsPodSafe(
        void* (__fastcall* fnGetCtx)(void*, void*),
        Address fs,
        Address regionFac,
        FortGroupInfoPod* outGroups,
        std::size_t maxGroups)
    {
        if (!fnGetCtx || !fs || !regionFac || !outGroups || maxGroups == 0)
            return 0;
        __try
        {
            void* ctx = fnGetCtx(reinterpret_cast<void*>(fs + 0x98), reinterpret_cast<void*>(regionFac));
            return ReadFortGroupsFromCtxPodSafe(reinterpret_cast<Address>(ctx), outGroups, maxGroups);
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            return 0;
        }
    }

    __declspec(noinline) std::size_t ReadFortGroupSlotsPodSafe(
        Address groupPtr,
        FortSlotRawPod* outSlots,
        std::size_t maxSlots)
    {
        if (!groupPtr || !outSlots || maxSlots == 0)
            return 0;
        __try
        {
            const Address sBegin = *reinterpret_cast<const Address*>(groupPtr + 0x08);
            const Address sEnd = *reinterpret_cast<const Address*>(groupPtr + 0x10);
            if (!FastPtrOk(reinterpret_cast<const void*>(sBegin)) ||
                !FastPtrOk(reinterpret_cast<const void*>(sEnd)) ||
                ((sBegin & 7u) != 0u) || sEnd <= sBegin)
            {
                return 0;
            }
            std::size_t count = (sEnd - sBegin) / sizeof(Address);
            if (count > maxSlots) count = maxSlots;
            std::size_t outCount = 0;
            for (std::size_t i = 0; i < count; ++i)
            {
                const Address sPtr = *reinterpret_cast<const Address*>(sBegin + i * sizeof(Address));
                if (!FastPtrOk(reinterpret_cast<const void*>(sPtr)) || ((sPtr & 7u) != 0u))
                    continue;
                FortSlotRawPod raw{};
                raw.slotRec = *reinterpret_cast<const Address*>(sPtr);
                raw.p08 = *reinterpret_cast<const Address*>(sPtr + 0x08);
                raw.p10 = *reinterpret_cast<const Address*>(sPtr + 0x10);
                raw.entry1C = *reinterpret_cast<const std::uint8_t*>(sPtr + 0x1C);
                if (raw.p08 && FastPtrOk(reinterpret_cast<const void*>(raw.p08)))
                {
                    raw.rowIdx = *reinterpret_cast<const std::uint8_t*>(raw.p08 + 8);
                    raw.colIdx = *reinterpret_cast<const std::uint8_t*>(raw.p08 + 9);
                }
                if (raw.p10 && FastPtrOk(reinterpret_cast<const void*>(raw.p10)))
                    raw.fmIdx10 = *reinterpret_cast<const std::uint32_t*>(raw.p10 + 8);
                outSlots[outCount++] = raw;
            }
            return outCount;
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            return 0;
        }
    }

    __declspec(noinline) std::size_t FindFmPoolIndexPodSafe(Address ctxAddr, Address targetFm)
    {
        if (!ctxAddr || !targetFm)
            return static_cast<std::size_t>(~0u);
        __try
        {
            const Address pool = *reinterpret_cast<const Address*>(ctxAddr + 0x20);
            if (!FastPtrOk(reinterpret_cast<const void*>(pool)) || ((pool & 7u) != 0u))
                return static_cast<std::size_t>(~0u);
            const Address begin = *reinterpret_cast<const Address*>(pool + 0x18);
            const Address end = *reinterpret_cast<const Address*>(pool + 0x20);
            if (!FastPtrOk(reinterpret_cast<const void*>(begin)) ||
                !FastPtrOk(reinterpret_cast<const void*>(end)) ||
                ((begin & 7u) != 0u) || end <= begin)
                return static_cast<std::size_t>(~0u);
            std::size_t count = (end - begin) / sizeof(Address);
            if (count > 1024) count = 1024;
            for (std::size_t i = 0; i < count; ++i)
            {
                if (*reinterpret_cast<const Address*>(begin + i * sizeof(Address)) == targetFm)
                    return i;
            }
            return static_cast<std::size_t>(~0u);
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            return static_cast<std::size_t>(~0u);
        }
    }

    __declspec(noinline) bool EvalPlayerOffenseSlotPodSafe(
        void* (__fastcall* fnGetSlotLeader)(void*, void*, void*, void*),
        bool (__fastcall* fnCheckEntry1C)(void*, void*, void*),
        bool (__fastcall* fnChk4F66D8)(void*, void*, void*),
        bool (__fastcall* fnIsDeadBit2)(void*),
        Address fs,
        Address facRec,
        Address ctxAddr,
        Address groupRec,
        const FortSlotRawPod& rawSlot,
        FortSlotEvalPod& outEval)
    {
        outEval = {};
        outEval.slotRec = rawSlot.slotRec;
        outEval.p08 = rawSlot.p08;
        outEval.p10 = rawSlot.p10;
        outEval.rowIdx = rawSlot.rowIdx;
        outEval.colIdx = rawSlot.colIdx;
        outEval.fmIdx10 = rawSlot.fmIdx10;
        outEval.entry1C = rawSlot.entry1C;
        outEval.poolIdx = static_cast<std::size_t>(~0u);
        if (!fnGetSlotLeader || !fnCheckEntry1C || !fs || !facRec || !groupRec || !rawSlot.slotRec)
            return false;
        __try
        {
            outEval.res7362F4 = fnCheckEntry1C(
                reinterpret_cast<void*>(fs),
                reinterpret_cast<void*>(facRec),
                reinterpret_cast<void*>(rawSlot.slotRec));
            void* fmPtr = fnGetSlotLeader(
                reinterpret_cast<void*>(fs),
                reinterpret_cast<void*>(facRec),
                reinterpret_cast<void*>(groupRec),
                reinterpret_cast<void*>(rawSlot.slotRec));
            const Address fm = reinterpret_cast<Address>(fmPtr);
            outEval.fm = fm;
            if (fm && FastPtrOk(fmPtr) && ((fm & 7u) == 0u))
            {
                outEval.flags508 = *reinterpret_cast<const std::uint64_t*>(fm + FmOffset::Flags);
                outEval.charRec = *reinterpret_cast<const Address*>(fm + FmOffset::CharacterRecord);
                outEval.rowRec = *reinterpret_cast<const Address*>(fm + FmOffset::FactionRow);
                outEval.spawned = *reinterpret_cast<const Address*>(fm + FmOffset::SpawnedChar);
                outEval.evt = *reinterpret_cast<const Address*>(fm + FmOffset::FactionEvent);
                outEval.nameHash = *reinterpret_cast<const std::uint32_t*>(fm + FmOffset::NameStringHash);
                outEval.id174 = *reinterpret_cast<const std::uint32_t*>(fm + 0x174);
                outEval.levelRaw = *reinterpret_cast<const std::uint32_t*>(fm + FmOffset::MenaceLevel);
                outEval.poolIdx = FindFmPoolIndexPodSafe(ctxAddr, fm);
                outEval.resBit2 = fnIsDeadBit2 ? fnIsDeadBit2(fmPtr) : ((outEval.flags508 & 0x04ULL) != 0);
                outEval.res4F66D8 = fnChk4F66D8
                    ? fnChk4F66D8(reinterpret_cast<void*>(fs), reinterpret_cast<void*>(facRec), fmPtr)
                    : false;
            }
            outEval.evalOk = true;
            return true;
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            outEval.evalOk = false;
            return false;
        }
    }

    std::string ExtractBaseRegionKey(const std::string& facName)
    {
        std::string low = facName;
        std::transform(low.begin(), low.end(), low.begin(), [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
        if (low.rfind("invasionfaction_", 0) == 0)
            return low.substr(16);
        if (low.rfind("faction_", 0) == 0)
            return low.substr(8);
        return low;
    }

    void RefreshSiegeStateAndScanFactions(Address base, bool fullMultiFactionScan, Address playerHint, const char* callerTag)
    {
        if (!base)
            return;

        if (void* liveMgr = GetLiveBundleMgr())
        {
            const Address mgrAddr = reinterpret_cast<Address>(liveMgr);
            if (g_cachedBundleMgr.load(std::memory_order_relaxed) != mgrAddr)
            {
                ResetMapTransitionState(mgrAddr, "FactionScan");
                fullMultiFactionScan = true;
            }
        }

        const ULONGLONG now = GetTickCount64();
        const bool fortAssaultEnabled = IsFortAssaultEnabledFlag(base);
        ULONGLONG fortStart = g_fortAssaultStartTick.load(std::memory_order_relaxed);
        if (fortAssaultEnabled)
        {
            if (fortStart == 0)
            {
                fortStart = now;
                g_fortAssaultStartTick.store(now, std::memory_order_release);
                fullMultiFactionScan = true;
            }
            if (!g_siegeSummaryLoggedForMap.load(std::memory_order_relaxed) && (now - fortStart >= 1800ULL))
                fullMultiFactionScan = true;
        }
        else if (fortStart != 0)
        {
            fortStart = 0;
            g_fortAssaultStartTick.store(0, std::memory_order_release);
            g_siegeSummaryLoggedForMap.store(false, std::memory_order_release);
            g_slotDiagDumpsForMap.store(0, std::memory_order_release);
            g_postFortGameplayTicks.store(0, std::memory_order_release);
            g_openWorldPoLoggedForMap.store(false, std::memory_order_release);
            g_poGroupMissLogged.store(false, std::memory_order_release);
        }

        // Read-only mission+0x1C8 check first so SiegeScan, PO_Diag, and SiegeFallback all share exact counts!
        bool missionHasAllyBoss = false;
        int misEntCount = 0;
        int misAllyCount = 0;
        int misWkCount = 0;
        int misBgCount = 0;
        if (auto fnGetMission = ResolveFn<void*(__fastcall*)(void*)>(Rva::GetActiveMission))
        {
            if (auto fnResolveHandle = ResolveFn<void*(__fastcall*)(const void*)>(Rva::ResolveFmHandle))
            {
                void* mission = fnGetMission(nullptr);
                const Address curMission = reinterpret_cast<Address>(mission);
                if (curMission != 0)
                {
                    const Address prevMission = g_lastMissionPtr.exchange(curMission, std::memory_order_relaxed);
                    if (prevMission != curMission && (prevMission != 0 || g_fallbackSpawnedThisMap.load(std::memory_order_relaxed) > 0))
                    {
                        g_slotDiagDumpsForMap.store(0, std::memory_order_release);
                        g_siegeSummaryLoggedForMap.store(false, std::memory_order_release);
                        g_postFortGameplayTicks.store(0, std::memory_order_release);
                        g_poGroupMissLogged.store(false, std::memory_order_release);
                        g_siegeLatchedForMap.store(false, std::memory_order_release);
                        g_fallbackSpawnedThisMap.store(0, std::memory_order_release);
                        g_lastFallbackSpawnTick.store(0, std::memory_order_release);
                        {
                            std::lock_guard<std::mutex> lock(g_fallbackMutex);
                            g_fallbackAttemptedFms.fill(0);
                            g_fallbackAttemptIdx = 0;
                        }
                        fortStart = fortAssaultEnabled ? now : 0;
                        g_fortAssaultStartTick.store(fortStart, std::memory_order_release);
                        fullMultiFactionScan = true;
                    }
                }
                Address listPtr = 0, mBegin = 0, mEnd = 0;
                if (FastPtrOk(mission) &&
                    TryReadDirectSafe(reinterpret_cast<Address>(mission) + 0x1C8, listPtr) &&
                    FastPtrOk(reinterpret_cast<const void*>(listPtr)) && ((listPtr & 7u) == 0u) &&
                    TryReadDirectSafe(listPtr, mBegin) && TryReadDirectSafe(listPtr + 8, mEnd) &&
                    FastPtrOk(reinterpret_cast<const void*>(mBegin)) && FastPtrOk(reinterpret_cast<const void*>(mEnd)) &&
                    mEnd > mBegin)
                {
                    std::size_t mCount = (mEnd - mBegin) / 0x38;
                    if (mCount > 64) mCount = 64;
                    for (std::size_t i = 0; i < mCount; ++i)
                    {
                        const Address entry = mBegin + i * 0x38;
                        struct FmHandle16 { Address facPtr; std::uint32_t idx; std::uint32_t pad; } handle{};
                        if (!TryReadDirectSafe(entry + 0x20, handle.facPtr) ||
                            !TryReadDirectSafe(entry + 0x28, handle.idx) ||
                            !FastPtrOk(reinterpret_cast<const void*>(handle.facPtr)) ||
                            handle.idx == 0xFFFFFFFFu)
                            continue;
                        void* fmPtr = fnResolveHandle(&handle);
                        const Address fm = reinterpret_cast<Address>(fmPtr);
                        if (!FastPtrOk(fmPtr) || ((fm & 7u) != 0u))
                            continue;
                        ++misEntCount;
                        std::uint64_t f = 0;
                        Address cRec = 0;
                        if (TryReadDirectSafe(fm + FmOffset::Flags, f) && ((f & (1ULL << 27)) != 0))
                        {
                            ++misAllyCount;
                            if (TryReadDirectSafe(fm + FmOffset::CharacterRecord, cRec) && IsBossModelFast(cRec))
                            {
                                missionHasAllyBoss = true;
                                if (IsLeashableNazgulRecord(cRec))
                                    ++misWkCount;
                                else
                                    ++misBgCount;
                            }
                        }
                    }
                }
            }
        }

        bool anyRowlessFollower = false;
        bool anyRowlessBossFollower = false;
        bool anyBossFmFound = false;
        bool anyWkFmFound = false;
        bool anyBossSpawnedLive = false;

        int wkTotal = 0, wkAlive = 0, wkRowless = 0, wkSpawned = 0, wkBit2 = 0, wkEvt = 0;
        int bgTotal = 0, bgAlive = 0, bgRowless = 0, bgSpawned = 0, bgBit2 = 0;

        struct FallbackCandidate
        {
            Address fm{};
            Address charRec{};
            std::uint64_t flags508{};
            Address evt{};
            std::uint8_t sourceTag{}; // 0=Rowless, 1=PO, 2=PO_Cache, 3=PoolSafety
        };
        struct LivePoolBoss
        {
            Address fm{};
            Address facRec{};
            Address charRec{};
            std::uint64_t flags508{};
            Address evt{};
            Address spawned{};
            std::uint32_t nameHash{};
            std::uint32_t id174{};
            std::uint32_t levelRaw{};
            std::size_t poolIdx{};
        };
        std::array<FallbackCandidate, 14> fallbackCandidates{};
        std::size_t fallbackCandidateCount = 0;
        std::array<LivePoolBoss, 64> livePoolBosses{};
        std::size_t livePoolBossCount = 0;
        std::array<Address, 64> seenBossFms{};
        std::size_t seenBossCount = 0;
        std::array<FortSlotEvalPod, 12> poSlots{};
        std::size_t poSlotCount = 0;
        std::size_t fortGroupCount = 0;
        std::size_t poNonNullCount = 0;
        std::size_t poCtxScanned = 0;
        Address poGroupRec = 0;
        Address poWinnerFac = 0;
        Address poWinnerCtx = 0;
        Address poRegionFac = 0;

        auto fnGetCtx = ResolveFn<void*(__fastcall*)(void*, void*)>(Rva::GetArmyContext);
        Address gm = 0, fs = 0;
        if (TryReadDirectSafe(base + Rva::GlobalGameManagerPtr, gm) && FastPtrOk(reinterpret_cast<const void*>(gm)) &&
            TryReadDirectSafe(gm + 0x6C68, fs) && FastPtrOk(reinterpret_cast<const void*>(fs)))
        {
            std::array<Address, 128> scannedPools{};
            std::size_t scannedPoolCount = 0;

            auto scanCtx = [&](Address ctxAddr, Address ctxFacRec)
            {
                if (!FastPtrOk(reinterpret_cast<const void*>(ctxAddr)))
                    return;
                // Verified at 0x14018DDD4 and 0x141B5C454: pool = *(ctx + 0x20); begin/end = *(pool + 0x18/+0x20)
                Address pool = 0;
                if (!TryReadDirectSafe(ctxAddr + 0x20, pool) ||
                    !FastPtrOk(reinterpret_cast<const void*>(pool)) ||
                    ((pool & 7u) != 0u))
                {
                    return;
                }
                for (std::size_t s = 0; s < scannedPoolCount; ++s)
                {
                    if (scannedPools[s] == pool)
                        return;
                }
                if (scannedPoolCount < scannedPools.size())
                    scannedPools[scannedPoolCount++] = pool;

                Address begin = 0, end = 0;
                if (!TryReadDirectSafe(pool + 0x18, begin) ||
                    !TryReadDirectSafe(pool + 0x20, end) ||
                    !FastPtrOk(reinterpret_cast<const void*>(begin)) ||
                    !FastPtrOk(reinterpret_cast<const void*>(end)) ||
                    ((begin & 7u) != 0u) ||
                    end <= begin)
                {
                    return;
                }
                std::size_t count = (end - begin) / sizeof(Address);
                if (count > 1024)
                    count = 1024;

                for (std::size_t i = 0; i < count; ++i)
                {
                    Address fm = 0;
                    if (!TryReadDirectSafe(begin + i * sizeof(Address), fm) ||
                        !FastPtrOk(reinterpret_cast<const void*>(fm)) ||
                        ((fm & 7u) != 0u))
                    {
                        continue;
                    }

                    std::uint64_t flags508 = 0;
                    Address rowRec = 0, charRec = 0, spawned = 0, evt = 0;
                    if (!TryReadDirectSafe(fm + FmOffset::Flags, flags508) ||
                        !TryReadDirectSafe(fm + FmOffset::FactionRow, rowRec))
                    {
                        continue;
                    }
                    // Verified in ShadowOfWar.exe: 0x114DFD8 / 0x1AC51A5 prove bit 1 (0x02) = GetIsSpawned(), NOT Dead!
                    // bit 2 (0x04) = blocked/dead (0x114DFE8 / 0x1AC44BC).
                    const bool isSpawnedBit1 = ((flags508 & 0x02ULL) != 0);
                    const bool isDeadBit2 = ((flags508 & 0x04ULL) != 0);
                    const bool isFollowerBit27 = ((flags508 & (1ULL << 27)) != 0);
                    const bool isRowless = (rowRec == 0);
                    if (isFollowerBit27 && !isDeadBit2 && isRowless)
                        anyRowlessFollower = true;

                    if (!TryReadDirectSafe(fm + FmOffset::CharacterRecord, charRec) || !IsBossModelFast(charRec))
                        continue;

                    bool alreadySeen = false;
                    for (std::size_t b = 0; b < seenBossCount; ++b)
                    {
                        if (seenBossFms[b] == fm)
                        {
                            alreadySeen = true;
                            break;
                        }
                    }
                    if (!alreadySeen && seenBossCount < seenBossFms.size())
                        seenBossFms[seenBossCount++] = fm;
                    TryReadDirectSafe(fm + FmOffset::SpawnedChar, spawned);
                    TryReadDirectSafe(fm + FmOffset::FactionEvent, evt);
                    if (isFollowerBit27 && !isDeadBit2 && isRowless)
                        anyRowlessBossFollower = true;
                    if (!alreadySeen && livePoolBossCount < livePoolBosses.size())
                    {
                        LivePoolBoss lb{};
                        lb.fm = fm;
                        lb.facRec = ctxFacRec;
                        lb.charRec = charRec;
                        lb.flags508 = flags508;
                        lb.evt = evt;
                        lb.spawned = spawned;
                        lb.poolIdx = i;
                        TryReadDirectSafe(fm + FmOffset::NameStringHash, lb.nameHash);
                        TryReadDirectSafe(fm + 0x174, lb.id174);
                        TryReadDirectSafe(fm + FmOffset::MenaceLevel, lb.levelRaw);
                        livePoolBosses[livePoolBossCount++] = lb;
                    }

                    anyBossFmFound = true;
                    const bool isWk = IsLeashableNazgulRecord(charRec);
                    if (!alreadySeen)
                    {
                        if (isWk)
                        {
                            ++wkTotal;
                            if (!isDeadBit2) ++wkAlive;
                            if (!isDeadBit2 && isFollowerBit27 && isRowless) ++wkRowless;
                            if (spawned != 0 || isSpawnedBit1) ++wkSpawned;
                            if (isDeadBit2) ++wkBit2;
                            if (!isDeadBit2 && evt != 0) ++wkEvt;
                        }
                        else
                        {
                            ++bgTotal;
                            if (!isDeadBit2) ++bgAlive;
                            if (!isDeadBit2 && isFollowerBit27 && isRowless) ++bgRowless;
                            if (spawned != 0 || isSpawnedBit1) ++bgSpawned;
                            if (isDeadBit2) ++bgBit2;
                        }
                    }

                    if (isWk)
                    {
                        anyWkFmFound = true;
                        TrackActiveWkFm(fm);
                    }
                    if (spawned != 0)
                    {
                        if (!isDeadBit2)
                            anyBossSpawnedLive = true;
                        RegisterSpawnedBossEntity(spawned, fm, charRec);
                    }
                    if (g_tgRecords.charSauronWar && charRec == g_tgRecords.charSauronWar)
                    {
                        static std::array<Address, 16> s_loggedSauronSeen{};
                        static std::size_t s_loggedSauronSeenCount = 0;
                        bool loggedBefore = false;
                        for (std::size_t k = 0; k < s_loggedSauronSeenCount; ++k)
                        {
                            if (s_loggedSauronSeen[k] == fm) { loggedBefore = true; break; }
                        }
                        if (!loggedBefore && s_loggedSauronSeenCount < s_loggedSauronSeen.size())
                        {
                            s_loggedSauronSeen[s_loggedSauronSeenCount++] = fm;
                            std::int32_t rawLvl = 0;
                            TryReadDirectSafe(fm + FmOffset::MenaceLevel, rawLvl);
                            bool hW = false, hM = false, hAny = false, hSrnMace = false;
                            SummarizeFMInventory(fm, hW, hM, hAny, nullptr, nullptr, nullptr, nullptr, nullptr, &hSrnMace);
                            CF_LOG_VERBOSE(
                                "Captain Forms: [SAURON-WF-SEEN] fm=0x%llx lvl=%d flags=0x%llx row=0x%llx hasMace=%d spawned=0x%llx",
                                static_cast<unsigned long long>(fm),
                                static_cast<int>(rawLvl + 1),
                                static_cast<unsigned long long>(flags508),
                                static_cast<unsigned long long>(rowRec),
                                hSrnMace ? 1 : 0,
                                static_cast<unsigned long long>(spawned));
                        }
                    }
                    if (g_tgRecords.charAnnatar && charRec == g_tgRecords.charAnnatar)
                    {
                        static std::array<Address, 16> s_loggedAnnSeen{};
                        static std::size_t s_loggedAnnSeenCount = 0;
                        bool loggedBefore = false;
                        for (std::size_t k = 0; k < s_loggedAnnSeenCount; ++k)
                        {
                            if (s_loggedAnnSeen[k] == fm) { loggedBefore = true; break; }
                        }
                        if (!loggedBefore && s_loggedAnnSeenCount < s_loggedAnnSeen.size())
                        {
                            s_loggedAnnSeen[s_loggedAnnSeenCount++] = fm;
                            std::int32_t rawLvl = 0;
                            TryReadDirectSafe(fm + FmOffset::MenaceLevel, rawLvl);
                            bool hasSw = false, hasHr = false;
                            GetAnnatarEquippedFlags(fm, hasSw, hasHr);
                            CF_LOG_VERBOSE(
                                "Captain Forms: [ANNATAR-SEEN] fm=0x%llx lvl=%d flags=0x%llx row=0x%llx hasSword=%d hasHair=%d spawned=0x%llx",
                                static_cast<unsigned long long>(fm),
                                static_cast<int>(rawLvl + 1),
                                static_cast<unsigned long long>(flags508),
                                static_cast<unsigned long long>(rowRec),
                                hasSw ? 1 : 0,
                                hasHr ? 1 : 0,
                                static_cast<unsigned long long>(spawned));
                        }
                    }
                    if (g_tgRecords.charCastamir && charRec == g_tgRecords.charCastamir)
                    {
                        static std::array<Address, 16> s_loggedCasSeen{};
                        static std::size_t s_loggedCasSeenCount = 0;
                        bool loggedBefore = false;
                        for (std::size_t k = 0; k < s_loggedCasSeenCount; ++k)
                        {
                            if (s_loggedCasSeen[k] == fm) { loggedBefore = true; break; }
                        }
                        if (!loggedBefore && s_loggedCasSeenCount < s_loggedCasSeen.size())
                        {
                            s_loggedCasSeen[s_loggedCasSeenCount++] = fm;
                            std::int32_t rawLvl = 0;
                            Address casRoleRec = 0;
                            TryReadDirectSafe(fm + FmOffset::MenaceLevel, rawLvl);
                            TryReadDirectSafe(fm + FmOffset::RoleRecord, casRoleRec);
                            auto fnGetBgSlotSeen = ResolveFn<std::int32_t(__fastcall*)(void*)>(Rva::GetBodyguardSlot);
                            const std::int32_t casBgSlot = fnGetBgSlotSeen ? fnGetBgSlotSeen(reinterpret_cast<void*>(fm)) : -1;
                            CF_LOG_VERBOSE(
                                "Captain Forms: [CASTAMIR-SEEN] fm=0x%llx lvl=%d flags=0x%llx row=0x%llx role=0x%llx bgSlot=%d spawned=0x%llx",
                                static_cast<unsigned long long>(fm),
                                static_cast<int>(rawLvl + 1),
                                static_cast<unsigned long long>(flags508),
                                static_cast<unsigned long long>(rowRec),
                                static_cast<unsigned long long>(casRoleRec),
                                static_cast<int>(casBgSlot),
                                static_cast<unsigned long long>(spawned));
                        }
                    }
                    if (!isDeadBit2 && !IsBossFmCleanFast(fm))
                    {
                        AutoRepairBossFmForSpawn(fm, "FactionScan");
                        MarkBossFmClean(fm);
                    }
                    // v0.8.2: NEVER push arbitrary unslotted Rowless bosses from the global army pool into SiegeFallback!
                    // SiegeFallback MUST only spawn Bosses explicitly assigned to the active siege's PlayerOffense slots.
                }
            };

            // 1. Walk ALL Faction slots ONLY during map/Conquest turbo window or immediate Boss/Siege trigger
            if (fullMultiFactionScan)
            {
                Address slotsBase = 0;
                std::uint32_t slotCount = 0;
                if (TryReadDirectSafe(fs + 0x98, slotsBase) && FastPtrOk(reinterpret_cast<const void*>(slotsBase)) &&
                    TryReadDirectSafe(fs + 0xA0, slotCount) && slotCount > 0)
                {
                    if (slotCount > 256)
                        slotCount = 256;
                    for (std::uint32_t s = 0; s < slotCount; ++s)
                    {
                        const Address slot = slotsBase + static_cast<Address>(s) * 0x290;
                        Address facRec = 0;
                        if (!TryReadDirectSafe(slot, facRec) || !FastPtrOk(reinterpret_cast<const void*>(facRec)))
                            continue;
                        scanCtx(slot + 8, facRec);
                    }
                }
            }

            // 2. Always check RegionFaction (FS + 0x1B8) cheaply
            Address regionFac = 0;
            if (fnGetCtx && TryReadDirectSafe(fs + 0x1B8, regionFac) && regionFac)
            {
                if (void* ctx = fnGetCtx(reinterpret_cast<void*>(fs + 0x98), reinterpret_cast<void*>(regionFac)))
                    scanCtx(reinterpret_cast<Address>(ctx), regionFac);
            }
        }

        // Proactively warm Boss character & dynamic weapon bundles during turbo transitions or when any Boss FM exists
        if (anyBossFmFound || fullMultiFactionScan)
        {
            if (!g_bundlePreloadDone.load(std::memory_order_relaxed))
            {
                if (void* mgr = GetLiveBundleMgr())
                {
                    if ((anyWkFmFound || fullMultiFactionScan) && g_tgRecords.bundleWitchKing)
                        RequestBundleIfNeeded(mgr, g_tgRecords.bundleWitchKing, 1000, "FactionScanWK");
                    if ((anyWkFmFound || fullMultiFactionScan) && g_tgRecords.bundleIsildur)
                        RequestBundleIfNeeded(mgr, g_tgRecords.bundleIsildur, 1000, "FactionScanIS");
                    if ((anyWkFmFound || fullMultiFactionScan) && g_tgRecords.bundleSuladan)
                        RequestBundleIfNeeded(mgr, g_tgRecords.bundleSuladan, 1000, "FactionScanSUL");
                    if ((anyWkFmFound || fullMultiFactionScan) && g_tgRecords.bundleHelm)
                        RequestBundleIfNeeded(mgr, g_tgRecords.bundleHelm, 1000, "FactionScanHM");
                    if ((anyWkFmFound || fullMultiFactionScan) && g_tgRecords.bundleSauronWar)
                        RequestBundleIfNeeded(mgr, g_tgRecords.bundleSauronWar, 1000, "FactionScanSRNWF");
                    if ((anyWkFmFound || fullMultiFactionScan) && g_tgRecords.bundleAnnatar)
                        RequestBundleIfNeeded(mgr, g_tgRecords.bundleAnnatar, 1000, "FactionScanANN");
                    if (g_tgRecords.bundleBalrog)
                        RequestBundleIfNeeded(mgr, g_tgRecords.bundleBalrog, 1000, "FactionScanBG");
                }
            }
            if (!g_weaponsPreloadDone.load(std::memory_order_relaxed) && GetLiveDynResMgr() != nullptr)
                EnsureAllBossWeaponDynamicBundles("FactionScan", 1000);
        }

        // Multi-FactionCtx passive PlayerOffense scan (Open World caching + Siege fallback & diagnostics, ZERO inline hooks!)
        const int dumpsSoFar = g_slotDiagDumpsForMap.load(std::memory_order_relaxed);
        const int spawnedByFb = g_fallbackSpawnedThisMap.load(std::memory_order_relaxed);
        const ULONGLONG fortElapsedMs = (fortAssaultEnabled && fortStart != 0) ? (now - fortStart) : 0ULL;
        const int fortGpTicks = (fortAssaultEnabled && playerHint != 0)
            ? (g_postFortGameplayTicks.fetch_add(1, std::memory_order_relaxed) + 1)
            : g_postFortGameplayTicks.load(std::memory_order_relaxed);
        const bool isFallbackSiege = fortAssaultEnabled && misEntCount >= 6;
        const bool wantOpenWorldPo = (!fortAssaultEnabled && !g_openWorldPoLoggedForMap.load(std::memory_order_relaxed) && fullMultiFactionScan);
        const bool wantSlotDump1 = isFallbackSiege && dumpsSoFar == 0;
        const bool wantSlotDump2 = isFallbackSiege && dumpsSoFar == 1 && fortElapsedMs >= 1800ULL && misAllyCount == 0;
        // v0.7.3: Remove fortGpTicks deadlock (0x1A8B3A8 is a Begin/Acquire refcount method, NOT 60Hz PlayerUpdate!)
        // Gate strictly on real Siege mission (fortAssaultEnabled && misEntCount >= 6) + 1.8s..300s window.
        const bool wantPoFallbackScan = isFallbackSiege &&
            fortElapsedMs >= 1800ULL && fortElapsedMs <= 300000ULL &&
            (misAllyCount == 0 || spawnedByFb > 0) &&
            spawnedByFb < 6;
        if ((wantOpenWorldPo || wantSlotDump1 || wantSlotDump2 || wantPoFallbackScan) && fnGetCtx && fs)
        {
            struct FactionCand { Address facRec; Address ctxAddr; };
            std::array<FactionCand, 64> facCands{};
            std::size_t facCandCount = 0;

            Address regionFac = 0;
            if (TryReadDirectSafe(fs + 0x1B8, regionFac) && regionFac)
            {
                poRegionFac = regionFac;
                if (void* rCtx = fnGetCtx(reinterpret_cast<void*>(fs + 0x98), reinterpret_cast<void*>(regionFac)))
                    facCands[facCandCount++] = { regionFac, reinterpret_cast<Address>(rCtx) };
            }
            Address slotsBase = 0;
            std::uint32_t slotCount = 0;
            if (TryReadDirectSafe(fs + 0x98, slotsBase) && FastPtrOk(reinterpret_cast<const void*>(slotsBase)) &&
                TryReadDirectSafe(fs + 0xA0, slotCount) && slotCount > 0)
            {
                if (slotCount > 256) slotCount = 256;
                for (std::uint32_t s = 0; s < slotCount && facCandCount < facCands.size(); ++s)
                {
                    const Address fSlot = slotsBase + static_cast<Address>(s) * 0x290;
                    Address facRec = 0;
                    if (!TryReadDirectSafe(fSlot, facRec) || !FastPtrOk(reinterpret_cast<const void*>(facRec)))
                        continue;
                    const Address ctxAddr = fSlot + 8;
                    bool dup = false;
                    for (std::size_t k = 0; k < facCandCount; ++k)
                    {
                        if (facCands[k].ctxAddr == ctxAddr) { dup = true; break; }
                    }
                    if (!dup)
                        facCands[facCandCount++] = { facRec, ctxAddr };
                }
            }
            poCtxScanned = facCandCount;

            auto fnGetSlotLeader = ResolveFn<void*(__fastcall*)(void*, void*, void*, void*)>(Rva::GetSlotLeader);
            auto fnCheckEntry1C = ResolveFn<bool(__fastcall*)(void*, void*, void*)>(Rva::CheckEntry1C);
            auto fnChk4F66D8 = ResolveFn<bool(__fastcall*)(void*, void*, void*)>(Rva::Chk4F66D8);
            auto fnIsDeadBit2 = ResolveFn<bool(__fastcall*)(void*)>(Rva::IsDeadBit2);

            // v0.8.2: Strictly prioritize active RegionFaction (isReg=1) -> same base region suffix (e.g. Faction_volcano for InvasionFaction_Volcano)
            // Never let an unrelated region (e.g. Faction_MtnPass with 5 stale Orcs) hijack an invasion with only 2 Assault Leaders!
            struct PoFacDiagEntry
            {
                Address facRec{};
                bool isReg{};
                bool sameReg{};
                std::size_t nonNull{};
                std::size_t bosses{};
                std::size_t slots{};
            };
            std::array<PoFacDiagEntry, 16> poFacDiag{};
            std::size_t poFacDiagCount = 0;
            const std::string regFacName = poRegionFac ? ReadRecordName(poRegionFac) : "";
            const std::string regKey = regFacName.empty() ? "" : ExtractBaseRegionKey(regFacName);

            bool haveBest = false;
            int bestTier = 0;
            std::size_t bestNonNull = 0;
            for (std::size_t fc = 0; fc < facCandCount; ++fc)
            {
                std::array<FortGroupInfoPod, 16> groups{};
                const std::size_t gCnt = ReadFortGroupsFromCtxPodSafe(facCands[fc].ctxAddr, groups.data(), groups.size());
                if (gCnt == 0) continue;
                Address gRec = 0, gPtr = 0;
                for (std::size_t g = 0; g < gCnt; ++g)
                {
                    if (ContainsInsensitive(ReadRecordName(groups[g].groupRec), "PlayerOffense"))
                    {
                        gRec = groups[g].groupRec;
                        gPtr = groups[g].groupPtr;
                        break;
                    }
                }
                if (!gPtr || !gRec) continue;

                std::array<FortSlotRawPod, 12> rawSlots{};
                const std::size_t rawCount = ReadFortGroupSlotsPodSafe(gPtr, rawSlots.data(), rawSlots.size());
                std::array<FortSlotEvalPod, 12> evals{};
                std::size_t nonNull = 0;
                std::size_t bossCnt = 0;
                for (std::size_t s = 0; s < rawCount && s < evals.size(); ++s)
                {
                    EvalPlayerOffenseSlotPodSafe(
                        fnGetSlotLeader, fnCheckEntry1C, fnChk4F66D8, fnIsDeadBit2,
                        fs, facCands[fc].facRec, facCands[fc].ctxAddr, gRec, rawSlots[s], evals[s]);
                    if (evals[s].fm != 0)
                    {
                        ++nonNull;
                        if (IsBossModelFast(evals[s].charRec))
                            ++bossCnt;
                    }
                }
                const bool isReg = (poRegionFac != 0 && facCands[fc].facRec == poRegionFac);
                const std::string candName = ReadRecordName(facCands[fc].facRec);
                const bool sameReg = (!regKey.empty() && ExtractBaseRegionKey(candName) == regKey);
                if (nonNull > 0 && poFacDiagCount < poFacDiag.size())
                    poFacDiag[poFacDiagCount++] = { facCands[fc].facRec, isReg, sameReg, nonNull, bossCnt, rawCount };

                int tier = 0;
                if (isReg && nonNull > 0)
                    tier = 3;
                else if (sameReg && nonNull > 0)
                    tier = 2;
                else if (!fortAssaultEnabled && nonNull > 0)
                    tier = 1;

                if (tier > 0 && (!haveBest || tier > bestTier || (tier == bestTier && nonNull > bestNonNull)))
                {
                    haveBest = true;
                    bestTier = tier;
                    bestNonNull = nonNull;
                    poNonNullCount = nonNull;
                    fortGroupCount = gCnt;
                    poGroupRec = gRec;
                    poWinnerFac = facCands[fc].facRec;
                    poWinnerCtx = facCands[fc].ctxAddr;
                    poSlots = evals;
                    poSlotCount = rawCount < evals.size() ? rawCount : evals.size();
                }
            }

            if (wantOpenWorldPo && poSlotCount > 0)
            {
                g_openWorldPoLoggedForMap.store(true, std::memory_order_release);
                if (poNonNullCount > 0)
                {
                    std::lock_guard<std::mutex> lock(g_poCacheMutex);
                    g_poCachedLeaders.fill({});
                    g_poCachedFac = poWinnerFac;
                    int cached = 0;
                    for (std::size_t s = 0; s < poSlotCount && cached < 6; ++s)
                    {
                        const auto& e = poSlots[s];
                        if (!e.evalOk || !e.fm) continue;
                        g_poCachedLeaders[cached++] = { e.fm, e.charRec, e.nameHash, e.id174, e.levelRaw, e.poolIdx, true };
                    }
                    g_poCachedCount.store(cached, std::memory_order_release);
                }
                CF_LOG_VERBOSE(
                    "Captain Forms: PO_OpenWorld ctxCnt=%zu winFac=%s(0x%llx) isReg=%d nonNull=%zu/%zu cached=%d",
                    poCtxScanned,
                    poWinnerFac ? ReadRecordName(poWinnerFac).c_str() : "null",
                    static_cast<unsigned long long>(poWinnerCtx),
                    (poWinnerFac != 0 && poWinnerFac == poRegionFac) ? 1 : 0,
                    poNonNullCount, poSlotCount,
                    g_poCachedCount.load(std::memory_order_relaxed));
                for (std::size_t s = 0; s < poSlotCount; ++s)
                {
                    const auto& e = poSlots[s];
                    CF_LOG_VERBOSE(
                        "Captain Forms: POW[%zu] slot=%s p08=0x%llx(r%u,c%u) p10=0x%llx(i%u) fm=0x%llx rec=%s hash=0x%08x id174=0x%08x lvl=%u pidx=%zu",
                        s,
                        e.slotRec ? ReadRecordName(e.slotRec).c_str() : "null",
                        static_cast<unsigned long long>(e.p08), static_cast<unsigned>(e.rowIdx), static_cast<unsigned>(e.colIdx),
                        static_cast<unsigned long long>(e.p10), static_cast<unsigned>(e.fmIdx10),
                        static_cast<unsigned long long>(e.fm),
                        e.charRec ? ReadRecordName(e.charRec).c_str() : "null",
                        e.nameHash, e.id174, e.levelRaw + 1u, e.poolIdx);
                }
            }
            else if (wantSlotDump1 && poSlotCount == 0 && poCtxScanned > 0 && !g_poGroupMissLogged.exchange(true, std::memory_order_relaxed))
            {
                CF_LOG_VERBOSE(
                    "Captain Forms: PO_Diag PlayerOffense NAO encontrado em %zu FactionCtx (regFac=%s)",
                    poCtxScanned, regFacName.empty() ? "null" : regFacName.c_str());
            }

            if ((wantSlotDump1 || wantSlotDump2) && poFacDiagCount > 0)
            {
                for (std::size_t d = 0; d < poFacDiagCount; ++d)
                {
                    const auto& pd = poFacDiag[d];
                    CF_LOG_VERBOSE(
                        "Captain Forms: PO_AllFac[%zu] fac=%s isReg=%d sameReg=%d nonNull=%zu/%zu bosses=%zu",
                        d,
                        pd.facRec ? ReadRecordName(pd.facRec).c_str() : "null",
                        pd.isReg ? 1 : 0,
                        pd.sameReg ? 1 : 0,
                        pd.nonNull,
                        pd.slots,
                        pd.bosses);
                }
            }
        }

        if (wantSlotDump1 || wantSlotDump2)
        {
            const int dumpNum = g_slotDiagDumpsForMap.fetch_add(1, std::memory_order_relaxed) + 1;
            CF_LOG_VERBOSE(
                "Captain Forms: PO_Diag#%d (t=%llums src=%s pt=%u pu=%u sa=%u gp=%d fort=%d mis=%d/%d/%d/%d ctxCnt=%zu winFac=%s isReg=%d nonNull=%zu slots=%zu cache=%d)",
                dumpNum,
                static_cast<unsigned long long>(fortElapsedMs),
                callerTag ? callerTag : "?",
                g_ptCallCount.load(std::memory_order_relaxed),
                g_puCallCount.load(std::memory_order_relaxed),
                g_saCallCount.load(std::memory_order_relaxed),
                fortGpTicks,
                fortAssaultEnabled ? 1 : 0,
                misEntCount, misAllyCount, misWkCount, misBgCount,
                poCtxScanned,
                poWinnerFac ? ReadRecordName(poWinnerFac).c_str() : "null",
                (poWinnerFac != 0 && poWinnerFac == poRegionFac) ? 1 : 0,
                poNonNullCount, poSlotCount,
                g_poCachedCount.load(std::memory_order_relaxed));
            for (std::size_t s = 0; s < poSlotCount; ++s)
            {
                const auto& e = poSlots[s];
                CF_LOG_VERBOSE(
                    "Captain Forms: PO[%zu] slot=%s p08=0x%llx(r%u,c%u) p10=0x%llx(i%u) fm=0x%llx rec=%s res736=%d e1c=%u b2=%d res4F66=%d b1=%d b27=%d row=%d spn=0x%llx evt=0x%llx",
                    s,
                    e.slotRec ? ReadRecordName(e.slotRec).c_str() : "null",
                    static_cast<unsigned long long>(e.p08), static_cast<unsigned>(e.rowIdx), static_cast<unsigned>(e.colIdx),
                    static_cast<unsigned long long>(e.p10), static_cast<unsigned>(e.fmIdx10),
                    static_cast<unsigned long long>(e.fm),
                    e.charRec ? ReadRecordName(e.charRec).c_str() : "null",
                    e.res7362F4 ? 1 : 0,
                    static_cast<unsigned>(e.entry1C),
                    e.resBit2 ? 1 : 0,
                    e.res4F66D8 ? 1 : 0,
                    ((e.flags508 & 0x02ULL) != 0) ? 1 : 0,
                    ((e.flags508 & (1ULL << 27)) != 0) ? 1 : 0,
                    (e.rowRec != 0) ? 1 : 0,
                    static_cast<unsigned long long>(e.spawned),
                    static_cast<unsigned long long>(e.evt));
            }
        }

        // v0.8.2 Strict Assault-Roster SiegeFallback (ZERO PoolSafety, ZERO cross-region leaks!):
        // Tier 1: live PlayerOffense of the active siege region (isReg=1 or same base region suffix).
        // Tier 2: Open World PO_Cache strictly ONLY when live PlayerOffense is empty (poNonNullCount == 0) AND cache matches the same region.
        // If the player slotted only 2 Suladans (or 0 Bosses!), NEVER spawn any other Boss from the army pool!
        if (wantPoFallbackScan)
        {
            std::array<FallbackCandidate, 14> merged{};
            std::size_t mergedCount = 0;
            auto addUnique = [&](Address fm, Address charRec, std::uint64_t flags508, Address evt, std::uint8_t srcTag)
            {
                if (mergedCount >= merged.size() || !fm) return;
                for (std::size_t m = 0; m < mergedCount; ++m)
                {
                    if (merged[m].fm == fm) return;
                }
                merged[mergedCount++] = { fm, charRec, flags508, evt, srcTag };
            };

            // Tier 1: Live PlayerOffense slots of the active siege region (exact authoritative Assault Leaders roster!)
            for (std::size_t s = 0; s < poSlotCount; ++s)
            {
                const auto& e = poSlots[s];
                if (!e.evalOk || !e.fm || !IsBossModelFast(e.charRec)) continue;
                const bool alive = ((e.flags508 & 0x04ULL) == 0);
                const bool unspawned = (((e.flags508 & 0x02ULL) == 0) && e.spawned == 0);
                if (alive && unspawned)
                    addUnique(e.fm, e.charRec, e.flags508, e.evt, 1);
            }

            // Tier 2: Open World PO_Cache strictly ONLY when live PlayerOffense was completely empty AND came from the same region
            if (poNonNullCount == 0 && livePoolBossCount > 0)
            {
                std::array<PoCachedLeader, 6> cacheCopy{};
                Address cachedFac = 0;
                {
                    std::lock_guard<std::mutex> lock(g_poCacheMutex);
                    cacheCopy = g_poCachedLeaders;
                    cachedFac = g_poCachedFac;
                }
                const std::string curRegKey = poRegionFac ? ExtractBaseRegionKey(ReadRecordName(poRegionFac)) : "";
                const std::string cacheKey = cachedFac ? ExtractBaseRegionKey(ReadRecordName(cachedFac)) : "";
                const bool cacheMatchesRegion = (cachedFac != 0) &&
                    ((poRegionFac != 0 && cachedFac == poRegionFac) || (!curRegKey.empty() && cacheKey == curRegKey));
                if (cacheMatchesRegion)
                {
                    std::array<Address, 14> usedFms{};
                    std::size_t usedCount = 0;
                    for (const auto& c : cacheCopy)
                    {
                        if (!c.valid || !IsBossModelFast(c.charRec) || mergedCount >= 6) continue;
                        int bestIdx = -1;
                        int bestScore = -1;
                        for (std::size_t i = 0; i < livePoolBossCount; ++i)
                        {
                            const auto& lb = livePoolBosses[i];
                            if (lb.charRec != c.charRec) continue;
                            if (lb.facRec != 0 && lb.facRec != cachedFac &&
                                (cacheKey.empty() || ExtractBaseRegionKey(ReadRecordName(lb.facRec)) != cacheKey))
                                continue;
                            if ((lb.flags508 & 0x04ULL) != 0) continue; // bit 2 = dead/blocked
                            if (((lb.flags508 & 0x02ULL) != 0) || lb.spawned != 0) continue; // already spawned
                            bool alreadyUsed = false;
                            for (std::size_t u = 0; u < usedCount; ++u)
                            {
                                if (usedFms[u] == lb.fm) { alreadyUsed = true; break; }
                            }
                            if (alreadyUsed) continue;
                            int score = 0;
                            if (lb.fm == c.fm) score += 100;
                            if (lb.facRec == cachedFac) score += 50;
                            if (c.id174 != 0 && lb.id174 == c.id174) score += 40;
                            if (c.nameHash != 0 && lb.nameHash == c.nameHash) score += 20;
                            if (lb.levelRaw == c.levelRaw) score += 10;
                            if (c.poolIdx != static_cast<std::size_t>(~0u) && lb.poolIdx == c.poolIdx) score += 8;
                            if ((lb.flags508 & (1ULL << 27)) != 0) score += 4;
                            if (score > bestScore)
                            {
                                bestScore = score;
                                bestIdx = static_cast<int>(i);
                            }
                        }
                        if (bestIdx >= 0)
                        {
                            const auto& lb = livePoolBosses[bestIdx];
                            if (usedCount < usedFms.size()) usedFms[usedCount++] = lb.fm;
                            addUnique(lb.fm, lb.charRec, lb.flags508, lb.evt, 2);
                        }
                    }
                }
            }

            // Tier 3 (PoolSafety) REMOVED in v0.8.2: NEVER force-spawn unslotted Bosses from the global/region army pool!
            fallbackCandidates = merged;
            fallbackCandidateCount = mergedCount;
        }

        if (isFallbackSiege &&
            fullMultiFactionScan &&
            !g_siegeSummaryLoggedForMap.load(std::memory_order_relaxed) &&
            (now - fortStart >= 1800ULL))
        {
            g_siegeSummaryLoggedForMap.store(true, std::memory_order_release);
            CF_LOG_VERBOSE(
                "Captain Forms: SiegeScan src=%s pt=%u pu=%u sa=%u fortFlag=%d mis(ent=%d ally=%d wk=%d bg=%d) rowless=%d rowBoss=%d wk(tot=%d alive=%d rowless=%d spn=%d bit2=%d evt=%d) bg(tot=%d alive=%d rowless=%d spn=%d bit2=%d) bPre=%d wPre=%d poCnt=%zu/%zu cache=%d",
                callerTag ? callerTag : "?",
                g_ptCallCount.load(std::memory_order_relaxed),
                g_puCallCount.load(std::memory_order_relaxed),
                g_saCallCount.load(std::memory_order_relaxed),
                fortAssaultEnabled ? 1 : 0,
                misEntCount, misAllyCount, misWkCount, misBgCount,
                anyRowlessFollower ? 1 : 0,
                anyRowlessBossFollower ? 1 : 0,
                wkTotal, wkAlive, wkRowless, wkSpawned, wkBit2, wkEvt,
                bgTotal, bgAlive, bgRowless, bgSpawned, bgBit2,
                g_bundlePreloadDone.load(std::memory_order_relaxed) ? 1 : 0,
                g_weaponsPreloadDone.load(std::memory_order_relaxed) ? 1 : 0,
                poNonNullCount, poSlotCount,
                g_poCachedCount.load(std::memory_order_relaxed));
        }

        // v0.7.3 Guarded Conquest batch fallback: queue all missing Boss FMs (max 6) in one pass when real Siege mission is active
        // (fortAssaultEnabled && misEntCount >= 6) because 0x1A8B3A8/0x07924F0 can fire 22s-53s apart.
        static thread_local bool t_inSiegeFallback = false;
        if (!t_inSiegeFallback &&
            isFallbackSiege &&
            fallbackCandidateCount > 0 &&
            g_origQueueFmSpawn &&
            g_bundlePreloadDone.load(std::memory_order_relaxed) &&
            g_weaponsPreloadDone.load(std::memory_order_relaxed) &&
            (now - fortStart >= 1800ULL) &&
            (now - fortStart <= 300000ULL) &&
            (misAllyCount == 0 || g_fallbackSpawnedThisMap.load(std::memory_order_relaxed) > 0) &&
            g_fallbackSpawnedThisMap.load(std::memory_order_relaxed) < 6 &&
            (now - g_lastFallbackSpawnTick.load(std::memory_order_relaxed) >= 250ULL))
        {
            t_inSiegeFallback = true;
            Address playerEntity = playerHint;
            if (!playerEntity)
            {
                Address pBegin = 0, pEnd = 0;
                if (TryReadDirectSafe(base + Rva::GlobalPlayerEntityBegin, pBegin) &&
                    TryReadDirectSafe(base + Rva::GlobalPlayerEntityEnd, pEnd) &&
                    FastPtrOk(reinterpret_cast<const void*>(pBegin)) && pEnd > pBegin)
                {
                    TryReadDirectSafe(pBegin, playerEntity);
                }
            }
            Address clientShell = 0, subMgr = 0, spawnQueue = 0;
            auto fnPosCopy = ResolveFn<float*(__fastcall*)(void*, float*)>(Rva::PositionCopyFromObject);
            float basePosRot[16]{};
            bool posOk = false;
            if (FastPtrOk(reinterpret_cast<const void*>(playerEntity)) && fnPosCopy)
            {
                fnPosCopy(reinterpret_cast<void*>(playerEntity), basePosRot);
                posOk = std::isfinite(basePosRot[0]) && std::isfinite(basePosRot[1]) && std::isfinite(basePosRot[2]) &&
                    (std::fabs(basePosRot[0]) + std::fabs(basePosRot[2]) > 100.0f);
            }
            if (posOk &&
                TryReadDirectSafe(base + Rva::GlobalGameClientShell, clientShell) && FastPtrOk(reinterpret_cast<const void*>(clientShell)) &&
                TryReadDirectSafe(clientShell + 0x778, subMgr) && FastPtrOk(reinterpret_cast<const void*>(subMgr)) &&
                TryReadDirectSafe(subMgr + 0x30, spawnQueue) && FastPtrOk(reinterpret_cast<const void*>(spawnQueue)))
            {
                constexpr float kFallbackAngles[6] = { 0.523599f, 1.570796f, 2.617994f, 3.665191f, 4.712389f, 5.759587f };
                static const char* const kFbTags[4] = { "Rowless", "PO", "PO_Cache", "PoolSafety" };
                for (int batchIter = 0; batchIter < 6 && g_fallbackSpawnedThisMap.load(std::memory_order_relaxed) < 6; ++batchIter)
                {
                    Address chosenFm = 0, chosenChar = 0, chosenEvt = 0;
                    std::uint64_t chosenFlags = 0;
                    std::uint8_t chosenSrcTag = 0;
                    {
                        std::lock_guard<std::mutex> lock(g_fallbackMutex);
                        for (std::size_t c = 0; c < fallbackCandidateCount; ++c)
                        {
                            const Address fm = fallbackCandidates[c].fm;
                            bool attempted = false;
                            for (Address seen : g_fallbackAttemptedFms)
                            {
                                if (seen == fm)
                                {
                                    attempted = true;
                                    break;
                                }
                            }
                            if (!attempted)
                            {
                                g_fallbackAttemptedFms[g_fallbackAttemptIdx % g_fallbackAttemptedFms.size()] = fm;
                                ++g_fallbackAttemptIdx;
                                chosenFm = fm;
                                chosenChar = fallbackCandidates[c].charRec;
                                chosenFlags = fallbackCandidates[c].flags508;
                                chosenEvt = fallbackCandidates[c].evt;
                                chosenSrcTag = fallbackCandidates[c].sourceTag;
                                break;
                            }
                        }
                    }
                    if (!chosenFm)
                        break;

                    if (!IsBossFmCleanFast(chosenFm))
                    {
                        AutoRepairBossFmForSpawn(chosenFm, "SiegeFallback");
                        MarkBossFmClean(chosenFm);
                    }
                    std::uint64_t newFlags = chosenFlags;
                    const bool hadBit2 = ((chosenFlags & 0x04ULL) != 0);
                    if (hadBit2)
                        newFlags &= ~0x04ULL;
                    const bool addedBit27 = ((chosenFlags & (1ULL << 27)) == 0);
                    if (addedBit27)
                        newFlags |= (1ULL << 27); // Ensure PlayerFollower allied alignment
                    if (newFlags != chosenFlags)
                        WriteProtected(chosenFm + FmOffset::Flags, newFlags);

                    // Latch Siege immediately inside real Siege mission so spawned Bosses stay on the 0x41B6B4 Round-Robin leash
                    g_siegeLatchedForMap.store(true, std::memory_order_release);

                    float posRot[16]{};
                    std::memcpy(posRot, basePosRot, sizeof(posRot));
                    const int slotIdx = g_fallbackSpawnedThisMap.load(std::memory_order_relaxed);
                    const float ang = kFallbackAngles[slotIdx % 6];
                    const float radCm = 650.0f + static_cast<float>(slotIdx % 2) * 150.0f;
                    posRot[0] += std::cos(ang) * radCm;
                    posRot[1] += 50.0f;
                    posRot[2] += std::sin(ang) * radCm;
                    char emptyStr[32]{};
                    void* req = g_origQueueFmSpawn(
                        reinterpret_cast<void*>(spawnQueue),
                        reinterpret_cast<void*>(chosenFm),
                        posRot,
                        emptyStr,
                        nullptr,
                        0,
                        0);
                    if (req)
                        g_fallbackSpawnedThisMap.fetch_add(1, std::memory_order_relaxed);
                    g_lastFallbackSpawnTick.store(now, std::memory_order_relaxed);
                    CF_LOG_VERBOSE(
                        "Captain Forms: SiegeFallback[%s] src=%s QueueFmSpawn #%d fm=0x%llx(%s) bit2=%d addB27=%d evt=0x%llx pos=(%.0f,%.0f,%.0f) req=0x%llx",
                        kFbTags[chosenSrcTag & 3u],
                        callerTag ? callerTag : "?",
                        slotIdx + 1,
                        static_cast<unsigned long long>(chosenFm),
                        ReadRecordName(chosenChar).c_str(),
                        hadBit2 ? 1 : 0,
                        addedBit27 ? 1 : 0,
                        static_cast<unsigned long long>(chosenEvt),
                        posRot[0], posRot[1], posRot[2],
                        static_cast<unsigned long long>(reinterpret_cast<Address>(req)));
                }
            }
            t_inSiegeFallback = false;
        }

        // v0.8.7: Require real Siege/Conquest (fort=1 && misEnt>=6) — never trigger on Campaign Nemesis Missions (fort=0, misEnt=2)!
        // Cleanly clear latch only when !fortAssaultEnabled && misEntCount==0 so mid-siege Throne transitions never flicker off.
        if (!fortAssaultEnabled && misEntCount == 0)
            g_siegeLatchedForMap.store(false, std::memory_order_release);
        const bool isRealSiegeMission = (fortAssaultEnabled && misEntCount >= 6);
        if (isRealSiegeMission)
            g_siegeLatchedForMap.store(true, std::memory_order_release);

        const bool latchedSiege = g_siegeLatchedForMap.load(std::memory_order_relaxed);
        const bool detectedSiege = (isRealSiegeMission || latchedSiege || (fortAssaultEnabled && anyRowlessBossFollower));
        const bool finalLeashActive = detectedSiege; // v0.14.14-dev: ForceSiegeLeash NEVER fakes Siege in Campaign!
        const bool prevLeashActive = g_cachedSiegeActive.exchange(finalLeashActive, std::memory_order_release);
        if (anyBossSpawnedLive)
            g_hasLiveTrackedBoss.store(true, std::memory_order_release);
        if (prevLeashActive != finalLeashActive)
        {
            CF_LOG_VERBOSE(
                "Captain Forms: SiegeState %s -> %s (fort=%d misEnt=%d misAlly=%d misBoss=%d rowless=%d rowBoss=%d latch=%d force=%d bossLive=%d)",
                prevLeashActive ? "ACTIVE" : "STANDBY",
                finalLeashActive ? "ACTIVE" : "STANDBY",
                fortAssaultEnabled ? 1 : 0,
                misEntCount,
                misAllyCount,
                missionHasAllyBoss ? 1 : 0,
                anyRowlessFollower ? 1 : 0,
                anyRowlessBossFollower ? 1 : 0,
                latchedSiege ? 1 : 0,
                Settings::forceSiegeLeash ? 1 : 0,
                g_hasLiveTrackedBoss.load(std::memory_order_relaxed) ? 1 : 0);
        }
    }

    void RunMainThreadPeriodicTasks(Address playerHint, const char* callerTag)
    {
        static ULONGLONG s_lastLeashTick = 0;
        static ULONGLONG s_lastHeavyScanTick = 0;
        static ULONGLONG s_lastAnyTpTick = 0;
        const ULONGLONG now = GetTickCount64();
        const bool forceHeavy = g_forceImmediateSiegeScan.load(std::memory_order_relaxed);
        if (!forceHeavy && (now - s_lastLeashTick < 100ULL))
            return;
        g_autoTeleportTickDue.store(false, std::memory_order_relaxed);
        s_lastLeashTick = now;

        if (!g_running || !g_runtimeHooksReady.load(std::memory_order_acquire) || !g_tgRecords.witchKingReady)
            return;

        const Address base = g_gameBase.load(std::memory_order_relaxed);
        const Address imgEnd = g_gameImageEnd.load(std::memory_order_relaxed);
        if (!base)
            return;

        if (!g_weaponsPreloadDone.load(std::memory_order_relaxed) && GetLiveDynResMgr() != nullptr)
            EnsureAllBossWeaponDynamicBundles("Warmup", 1000);

        const bool inMapTurbo = (now < g_mapTransitionUntilTick.load(std::memory_order_relaxed));
        const ULONGLONG fortStartTick = g_fortAssaultStartTick.load(std::memory_order_relaxed);
        const bool inFortFallbackWindow = (fortStartTick != 0 &&
            (now - fortStartTick < 300000ULL) &&
            g_fallbackSpawnedThisMap.load(std::memory_order_relaxed) < 6);
        const ULONGLONG heavyIntervalMs = inMapTurbo ? 300ULL : (inFortFallbackWindow ? 500ULL : 5000ULL);

        // Heavy Tier (300ms during 14s map turbo, 500ms during FortAssault fallback window, else 5000ms RegionFaction)
        if (forceHeavy || s_lastHeavyScanTick == 0 || (now - s_lastHeavyScanTick >= heavyIntervalMs))
        {
            g_forceImmediateSiegeScan.store(false, std::memory_order_relaxed);
            s_lastHeavyScanTick = now;

            if (g_hasTrackedWk.load(std::memory_order_relaxed))
            {
                std::array<Address, 16> snapshot{};
                {
                    std::lock_guard<std::mutex> lock(g_wkTrackMutex);
                    snapshot = g_recentWkFms;
                }
                for (Address fm : snapshot)
                {
                    if (!FastPtrOk(reinterpret_cast<const void*>(fm)) || ((fm & 7u) != 0u))
                        continue;
                    Address charRec = 0, spawned = 0;
                    if (!TryReadDirectSafe(fm + FmOffset::CharacterRecord, charRec) || !IsLeashableNazgulRecord(charRec))
                        continue;
                    if (!TryReadDirectSafe(fm + FmOffset::SpawnedChar, spawned) || spawned == 0)
                        continue;
                    RegisterSpawnedBossEntity(spawned, fm, charRec);
                    const Address inv = fm + FmOffset::Inventory;
                    if (g_tgRecords.itemBrokenEvent)
                        ErasePassiveInvItem(inv, g_tgRecords.itemBrokenEvent);
                    if (g_tgRecords.charWitchKing && charRec == g_tgRecords.charWitchKing && g_tgRecords.itemIAmWk)
                        ErasePassiveInvItem(inv, g_tgRecords.itemIAmWk);
                    if (g_tgRecords.charIsildur && charRec == g_tgRecords.charIsildur && g_tgRecords.itemIAmIsildur)
                        ErasePassiveInvItem(inv, g_tgRecords.itemIAmIsildur);
                    if (((g_tgRecords.charTwin1 && charRec == g_tgRecords.charTwin1) ||
                         (g_tgRecords.charTwin2 && charRec == g_tgRecords.charTwin2)) &&
                        g_tgRecords.itemIAmNazgulGeneric)
                        ErasePassiveInvItem(inv, g_tgRecords.itemIAmNazgulGeneric);
                    if (g_tgRecords.charSuladan && charRec == g_tgRecords.charSuladan && g_tgRecords.itemIAmSuladan)
                        ErasePassiveInvItem(inv, g_tgRecords.itemIAmSuladan);
                    if (g_tgRecords.charHelm && charRec == g_tgRecords.charHelm && g_tgRecords.itemIAmHelm)
                        ErasePassiveInvItem(inv, g_tgRecords.itemIAmHelm);
                }
            }

            RefreshSiegeStateAndScanFactions(base, inMapTurbo || inFortFallbackWindow || forceHeavy, playerHint, callerTag);
        }

        // Light Tier: Staggered auto-leash via explicit CAICharacter::Teleport (base + 0x41B6B4).
        // - During real Siege/Conquest (siegeActive=true): leashes ALL tracked allied Bosses.
        // - Outside Siege (Campaign free roam / Nemesis Missions): leashes STRICTLY the player's actual assigned Bodyguard!
        // v0.14.14-dev: Do NOT gate on autoTeleportEnabled here so Twin2Fallback, ThroneRoomPause,
        // g_siegeTickActive/g_thronePausedActive, [AI-TGT], [BARANOR-VOX] & [IDRIL-VOX] ALWAYS stay alive!
        const bool siegeActive = g_cachedSiegeActive.load(std::memory_order_acquire);
        if (!g_hasLiveTrackedBoss.load(std::memory_order_acquire))
        {
            return;
        }
        if (now - s_lastAnyTpTick < 200ULL)
            return;

        Address playerEntity = playerHint;
        float px = 0.0f, py = 0.0f, pz = 0.0f;
        if (!playerEntity || !TryReadEntityPosSafe(playerEntity, px, py, pz))
        {
            Address playerBegin = 0, playerEnd = 0;
            playerEntity = 0;
            if (!TryReadDirectSafe(base + Rva::GlobalPlayerEntityBegin, playerBegin) ||
                !TryReadDirectSafe(base + Rva::GlobalPlayerEntityEnd, playerEnd) ||
                !playerBegin || playerBegin >= playerEnd ||
                !TryReadDirectSafe(playerBegin, playerEntity) || !playerEntity ||
                !TryReadEntityPosSafe(playerEntity, px, py, pz))
            {
                return;
            }
        }

        std::array<TrackedBossEntity, 64> bossSnapshot{};
        std::array<PairedTwin, 16> pairedSnapshot{};
        {
            std::lock_guard<std::mutex> lock(g_wkTrackMutex);
            bossSnapshot = g_trackedBossEntities;
            pairedSnapshot = g_pairedTwins;
        }

        struct TpCooldownSlot
        {
            Address ent{};
            ULONGLONG nextAllowedTick{};
            std::uint32_t failCount{};
            std::uint32_t angleStep{};
            std::uint32_t okTotal{};
            std::uint32_t failTotal{};
            float lastDistM{};
            const char* lastReason{};
        };
        static std::array<TpCooldownSlot, 64> s_cdSlots{};
        static std::size_t s_cdWriteIdx = 0;
        static std::size_t s_angleCounter = 0;
        static std::size_t s_rrCursor = 0;
        static ULONGLONG s_lastTelLogTick = 0;
        static Address s_lastTelMgr = 0;

        const Address curMgr = g_cachedBundleMgr.load(std::memory_order_relaxed);
        if (curMgr != s_lastTelMgr)
        {
            s_lastTelMgr = curMgr;
            s_cdSlots.fill({});
            s_cdWriteIdx = 0;
            s_angleCounter = 0;
            s_rrCursor = 0;
            s_lastTelLogTick = now;
        }

        const bool wantTelDump = (now - s_lastTelLogTick >= 10000ULL);
        const int maxDistM = std::clamp(Settings::autoTeleportMaxDistMeters, 15, 40);
        const float maxDistCm = static_cast<float>(maxDistM) * 100.0f;
        const float maxDistSq = maxDistCm * maxDistCm;
        constexpr float kMaxSanityDistSq = 100000.0f * 100000.0f; // 1000 m sanity cap
        constexpr float kSpreadAngles[8] = {
            0.785398f, 2.356194f, 3.926991f, 5.497787f,
            0.0f, 1.570796f, 3.141593f, 4.712389f
        };

        bool spawnMgrLoaded = false;
        Address listBegin = 0;
        std::size_t spawnCount = 0;
        auto loadSpawnMgr = [&]()
        {
            if (spawnMgrLoaded)
                return;
            spawnMgrLoaded = true;
            Address spawnMgr = 0, listEnd = 0;
            if (TryReadDirectSafe(base + Rva::GlobalAISpawnManager, spawnMgr) && FastPtrOk(reinterpret_cast<const void*>(spawnMgr)) &&
                TryReadDirectSafe(spawnMgr + 0x60, listBegin) &&
                TryReadDirectSafe(spawnMgr + 0x68, listEnd) &&
                FastPtrOk(reinterpret_cast<const void*>(listBegin)) && ((listBegin & 7u) == 0u) && listEnd > listBegin)
            {
                spawnCount = (listEnd - listBegin) / 0x40;
                if (spawnCount > 2048)
                    spawnCount = 2048;
            }
        };
        auto isEntInSpawnMgr = [&](Address ent) -> bool
        {
            loadSpawnMgr();
            for (std::size_t i = 0; i < spawnCount; ++i)
            {
                Address mgrEnt = 0;
                if (TryReadAddressSafe(listBegin + i * 0x40 + 0x20, mgrEnt) && mgrEnt == ent)
                    return true;
            }
            return false;
        };
        auto isEntityRetreating = [&](Address ent) -> bool
        {
            // Verified @ IsRetreating (RVA 0x2F9BA0): aiComp = *(ent + 0x2CE8); byte[ai + 0x940] != 0 || qword[ai + 0x968] != 0
            if (!ent || !FastPtrOk(reinterpret_cast<const void*>(ent)))
                return false;
            Address aiComp = 0;
            if (!TryReadDirectSafe(ent + 0x2CE8, aiComp) || !FastPtrOk(reinterpret_cast<const void*>(aiComp)))
                return false;
            std::uint8_t retFlag = 0;
            Address retOrder = 0;
            TryReadDirectSafe(aiComp + 0x940, retFlag);
            TryReadDirectSafe(aiComp + 0x968, retOrder);
            return (retFlag != 0) || (retOrder != 0);
        };
        auto isPairedTwin1Retreating = [&](Address twin2Ent) -> bool
        {
            for (const auto& p : pairedSnapshot)
            {
                if (p.twin2 == twin2Ent && p.twin1 != 0 && isEntityRetreating(p.twin1))
                    return true;
            }
            return false;
        };
        auto isPairedTwin2Alive = [&](Address ent) -> bool
        {
            if (!g_tgRecords.charTypeNazgul)
                return false;
            if (isEntityRetreating(ent) || isPairedTwin1Retreating(ent))
                return false;
            for (const auto& p : pairedSnapshot)
            {
                if (p.twin2 != ent || !p.twin1)
                    continue;
                if (!isEntInSpawnMgr(p.twin1))
                    continue;
                Address cType = 0;
                if (IsReadable(ent, 0x2B30) &&
                    TryReadDirectSafe(ent + 0x2B20, cType) &&
                    cType == g_tgRecords.charTypeNazgul)
                {
                    return true;
                }
            }
            return false;
        };

        // v0.8.4 Throne Room / Overlord Arena Pause:
        // Proven in BOTH Ullum76 (mgr 248->112) & jebrobidon (mgr 194->60): entering the Overlord Throne Room
        // keeps FortAssault latched while sending courtyard Assault Leaders into EM RETIRADA (49-57m outside).
        // Pause the 0x41B6B4 leash so courtyard leaders & Twin_2 are NEVER pulled through the Throne Room wall!
        static Address s_lastThroneMgr = 0;
        static std::size_t s_peakCourtyardMgr = 0;
        static bool s_thronePaused = false;
        loadSpawnMgr();
        if (curMgr != s_lastThroneMgr)
        {
            s_lastThroneMgr = curMgr;
            s_peakCourtyardMgr = 0;
            s_thronePaused = false;
        }
        if (spawnCount > s_peakCourtyardMgr)
            s_peakCourtyardMgr = spawnCount;
        int retreatingBossCount = 0;
        for (const auto& be : bossSnapshot)
        {
            if (!be.ent)
                continue;
            Address bch = be.ent;
            if (FastPtrOk(reinterpret_cast<const void*>(be.fm)) && ((be.fm & 7u) == 0u))
            {
                Address liveFmEnt = 0;
                if (TryReadDirectSafe(be.fm + FmOffset::SpawnedChar, liveFmEnt) && liveFmEnt != 0)
                    bch = liveFmEnt;
            }
            if (bch && bch != playerEntity && isEntityRetreating(bch))
                ++retreatingBossCount;
        }
        const bool wantThronePause =
            (s_peakCourtyardMgr >= 120 && spawnCount > 0 && spawnCount <= (s_peakCourtyardMgr * 55u) / 100u) ||
            (retreatingBossCount > 0 && spawnCount < 120);
        if (wantThronePause && !s_thronePaused)
        {
            s_thronePaused = true;
            CF_LOG_VERBOSE(
                "Captain Forms v0.8.5: ThroneRoomPause ON (mgr=%zu peak=%zu ret=%d) — coleira 0x41B6B4 pausada para nao puxar aliados EM RETIRADA!",
                spawnCount, s_peakCourtyardMgr, retreatingBossCount);
        }
        else if (!wantThronePause && s_thronePaused &&
                 (s_peakCourtyardMgr < 120 || spawnCount > (s_peakCourtyardMgr * 65u) / 100u) &&
                 retreatingBossCount == 0)
        {
            s_thronePaused = false;
            CF_LOG_VERBOSE(
                "Captain Forms v0.8.5: ThroneRoomPause OFF (mgr=%zu peak=%zu ret=%d)",
                spawnCount, s_peakCourtyardMgr, retreatingBossCount);
        }
        const bool thronePaused = siegeActive && s_thronePaused;
        g_siegeTickActive.store(siegeActive, std::memory_order_relaxed);
        g_thronePausedActive.store(thronePaused, std::memory_order_relaxed);

        // v0.8.0 Online Conquest / Siege Twin_2 fallback:
        // FortAssault skips SpawnMountForRider (0x1AA2414) on Assault Leaders (confirmed live in ergo712ee:
        // all 3 Twin_1 had Trait_DLC3_Nazgul_2_Mount resolved yet 0 Twin_2 spawned).
        // Wait 1.0s grace period per live Twin_1; skip if SetMountCore already paired it (0 duplicates in Campaign!).
        // Stagger strictly 1 call per 500ms, 1-shot per Twin_1 entity, offset 2.2m side-by-side.
        if (siegeActive && g_tgRecords.charTwin1 && g_tgRecords.charTwin2 && IsSickleChainDynamicLoaded())
        {
            struct Twin1FallbackState
            {
                Address ent{};
                Address fm{};
                ULONGLONG firstSeenTick{};
                bool attempted{};
            };
            static std::array<Twin1FallbackState, 32> s_twin1States{};
            static std::size_t s_twin1WriteIdx = 0;
            static Address s_lastTwin2Mgr = 0;
            static ULONGLONG s_lastTwin2SpawnTick = 0;
            static int s_twin2FbLogs = 0;
            static std::uint32_t s_twin2AngleStep = 0;

            if (curMgr != s_lastTwin2Mgr)
            {
                s_lastTwin2Mgr = curMgr;
                s_twin1States.fill({});
                s_twin1WriteIdx = 0;
                s_lastTwin2SpawnTick = 0;
                s_twin2FbLogs = 0;
                s_twin2AngleStep = 0;
            }

            if (now - s_lastTwin2SpawnTick >= 500ULL)
            {
                for (const auto& entry : bossSnapshot)
                {
                    if (!entry.ent || !entry.fm || entry.charRec != g_tgRecords.charTwin1)
                        continue;
                    if (!FastPtrOk(reinterpret_cast<const void*>(entry.fm)) || ((entry.fm & 7u) != 0u))
                        continue;

                    Address liveCh = entry.ent;
                    Address liveFmEnt = 0;
                    if (TryReadDirectSafe(entry.fm + FmOffset::SpawnedChar, liveFmEnt) && liveFmEnt != 0)
                        liveCh = liveFmEnt;
                    if (!liveCh || liveCh == playerEntity || !isEntInSpawnMgr(liveCh) || isEntityRetreating(liveCh))
                        continue;

                    std::uint64_t fmFlags = 0;
                    if (TryReadDirectSafe(entry.fm + FmOffset::Flags, fmFlags) && ((fmFlags & 0x04ULL) != 0))
                        continue;

                    Twin1FallbackState* st = nullptr;
                    for (auto& slot : s_twin1States)
                    {
                        if (slot.ent == liveCh && slot.fm == entry.fm)
                        {
                            st = &slot;
                            break;
                        }
                    }
                    if (!st)
                    {
                        st = &s_twin1States[s_twin1WriteIdx % s_twin1States.size()];
                        *st = { liveCh, entry.fm, now, false };
                        ++s_twin1WriteIdx;
                    }
                    if (st->attempted)
                        continue;

                    bool alreadyPaired = (FindLivePairedTwin2ForRider(liveCh) != 0);
                    if (!alreadyPaired)
                    {
                        for (const auto& p : pairedSnapshot)
                        {
                            if (p.twin1 == liveCh && p.twin2 != 0)
                            {
                                alreadyPaired = true;
                                break;
                            }
                        }
                    }
                    // v0.8.3: Proximity guard — skip fallback if any live non-FM friendly AI_Nazgul already stands within 15m!
                    if (!alreadyPaired && g_tgRecords.charTypeNazgul)
                    {
                        float lx = 0.0f, ly = 0.0f, lz = 0.0f;
                        if (TryReadEntityPosSafe(liveCh, lx, ly, lz))
                        {
                            loadSpawnMgr();
                            for (std::size_t si = 0; si < spawnCount; ++si)
                            {
                                Address cand = 0;
                                if (!TryReadAddressSafe(listBegin + si * 0x40 + 0x20, cand) || !cand || cand == liveCh || cand == playerEntity)
                                    continue;
                                if (!FastPtrOk(reinterpret_cast<const void*>(cand)))
                                    continue;
                                std::int32_t rIdx = 0;
                                Address ct = 0;
                                std::uint8_t isFol = 0, aliveB = 0;
                                Address calign = 0;
                                if (!TryReadDirectSafe(cand + 0x2710, rIdx) || rIdx != -1)
                                    continue;
                                if (!TryReadDirectSafe(cand + 0x2B20, ct) || ct != g_tgRecords.charTypeNazgul)
                                    continue;
                                if (!TryReadDirectSafe(cand + 0x2E71, aliveB) || aliveB == 0)
                                    continue;
                                TryReadDirectSafe(cand + 0x23B8, isFol);
                                TryReadDirectSafe(cand + 0x2410, calign);
                                if (isFol == 0 && !IsFriendlyAlignmentFast(calign))
                                    continue;
                                float cx = 0.0f, cy = 0.0f, cz = 0.0f;
                                if (!TryReadEntityPosSafe(cand, cx, cy, cz))
                                    continue;
                                const float dx = cx - lx, dy = cy - ly, dz = cz - lz;
                                if (dx * dx + dy * dy + dz * dz <= 1500.0f * 1500.0f)
                                {
                                    RecordPairedTwin(liveCh, cand);
                                    alreadyPaired = true;
                                    break;
                                }
                            }
                        }
                    }
                    if (alreadyPaired)
                    {
                        st->attempted = true;
                        continue;
                    }
                    if (now - st->firstSeenTick < 1000ULL)
                        continue;

                    // Resolve AI.Template:Nazgul_Twin_2 natively via GetMountAITemplate(fm) first;
                    // fallback to cached g_tgRecords.aiTplTwin2 strictly if role == DLC3_NazgulTwins.
                    const char* tplVia = "GetMountTpl";
                    Address mountTpl = TryGetMountAiTemplateSafe(base + Rva::GetMountAITemplate, entry.fm);
                    if (mountTpl && g_tgRecords.aiTplTwin2 && mountTpl != g_tgRecords.aiTplTwin2)
                        mountTpl = 0;
                    if (mountTpl && !g_tgRecords.aiTplTwin2 && ReadRecordName(mountTpl) != "Nazgul_Twin_2")
                        mountTpl = 0;
                    if (!mountTpl && g_tgRecords.aiTplTwin2 && g_tgRecords.roleSisters)
                    {
                        Address roleRec = 0;
                        if (TryReadDirectSafe(entry.fm + FmOffset::RoleRecord, roleRec) && roleRec == g_tgRecords.roleSisters)
                        {
                            mountTpl = g_tgRecords.aiTplTwin2;
                            tplVia = "RoleSistersFallback";
                        }
                    }

                    st->attempted = true;
                    s_lastTwin2SpawnTick = now;
                    if (!mountTpl)
                    {
                        if (s_twin2FbLogs < 16)
                        {
                            ++s_twin2FbLogs;
                            CF_LOG_VERBOSE(
                                "Captain Forms: Twin2Fallback skip (no mountTpl) twin1=0x%llx fm=0x%llx",
                                static_cast<unsigned long long>(liveCh),
                                static_cast<unsigned long long>(entry.fm));
                        }
                        break;
                    }

                    const Address twin2 = TrySpawnMountForRiderSafe(base + Rva::SpawnMountForRider, liveCh, mountTpl);
                    if (twin2)
                    {
                        RegisterSpawnedBossEntity(twin2, 0, g_tgRecords.charTwin2);
                        RecordPairedTwin(liveCh, twin2);
                        {
                            std::lock_guard<std::mutex> lock(g_wkTrackMutex);
                            pairedSnapshot = g_pairedTwins;
                        }
                        // Separate Twin_2 by ~2.2m beside Twin_1 (avoids clipping on same pixel)
                        float tx = 0.0f, ty = 0.0f, tz = 0.0f;
                        if (TryReadEntityPosSafe(liveCh, tx, ty, tz))
                        {
                            const float tAng = kSpreadAngles[(s_twin2AngleStep++) % 8];
                            const float sidePos[3] = {
                                tx + std::cos(tAng) * 220.0f,
                                ty + 50.0f,
                                tz + std::sin(tAng) * 220.0f
                            };
                            const float idQuat[4] = { 0.0f, 0.0f, 0.0f, 1.0f };
                            TryTeleportAiCharacterSafe(twin2, 0, 0, base + Rva::AiNpcTeleport, sidePos, idQuat);
                        }
                        // Insert into current bossSnapshot so LeashTel tracks it immediately on this tick
                        for (auto& bs : bossSnapshot)
                        {
                            if (bs.ent == twin2)
                                break;
                            if (bs.ent == 0)
                            {
                                bs = { twin2, 0, g_tgRecords.charTwin2 };
                                break;
                            }
                        }
                    }
                    if (s_twin2FbLogs < 16)
                    {
                        ++s_twin2FbLogs;
                        CF_LOG_VERBOSE(
                            "Captain Forms: Twin2Fallback spawned twin2=0x%llx for twin1=0x%llx (fm=0x%llx tpl=0x%llx via=%s)",
                            static_cast<unsigned long long>(twin2),
                            static_cast<unsigned long long>(liveCh),
                            static_cast<unsigned long long>(entry.fm),
                            static_cast<unsigned long long>(mountTpl),
                            tplVia);
                    }
                    break;
                }
            }
        }

        // Include non-FM allied Nazgul gang members (Method A: Twin_2 spawned by Twin_1's native gang trait!)
        // Verified offsets: +0x2710 == -1 (!IsFactionMember @ 0x1154898), +0x2B20 == Combat.CharacterType:AI_Nazgul (@ 0x115F9B3),
        // +0x23B8 == m_bIsPlayerFollower (@ 0x1156AF0), +0x2410 == alignment. Zero impact on Orcs, Balrog, or FM Captains.
        if (g_tgRecords.charTwin2 && g_tgRecords.charTypeNazgul)
        {
            loadSpawnMgr();
            std::size_t freeIdx = 0;
            auto isAlreadyTracked = [&](Address ent) -> bool
            {
                for (const auto& e : bossSnapshot)
                {
                    if (e.ent == ent)
                        return true;
                }
                return false;
            };
            for (std::size_t i = 0; i < spawnCount; ++i)
            {
                Address mgrEnt = 0;
                if (!TryReadAddressSafe(listBegin + i * 0x40 + 0x20, mgrEnt) || !mgrEnt || mgrEnt == playerEntity)
                    continue;
                if (!FastPtrOk(reinterpret_cast<const void*>(mgrEnt)) || isAlreadyTracked(mgrEnt))
                    continue;
                std::int32_t rosterIdx = 0;
                Address cType = 0;
                std::uint8_t isFolByte = 0;
                Address cAlign = 0;
                if (!TryReadDirectSafe(mgrEnt + 0x2710, rosterIdx) || rosterIdx != -1)
                    continue;
                if (!TryReadDirectSafe(mgrEnt + 0x2B20, cType) || cType != g_tgRecords.charTypeNazgul)
                    continue;
                TryReadDirectSafe(mgrEnt + 0x23B8, isFolByte);
                TryReadDirectSafe(mgrEnt + 0x2410, cAlign);
                if (isFolByte == 0 && !IsFriendlyAlignmentFast(cAlign))
                    continue;
                while (freeIdx < bossSnapshot.size() && bossSnapshot[freeIdx].ent != 0)
                    ++freeIdx;
                if (freeIdx >= bossSnapshot.size())
                    break;
                bossSnapshot[freeIdx] = { mgrEnt, 0, g_tgRecords.charTwin2 };
                RecordBossSrcId(mgrEnt, g_tgRecords.charTwin2);
                ++freeIdx;
            }
        }

        // v0.9.1: Strict UAF-safe boss validation, stale eviction, safe srcId refresh,
        //         Bodyguard-safe Follower Picker Rebuild (0x07D52B0 false->true),
        //         Autonomous Target Acquisition (NPC::SetCombatScriptedTarget @ 0x1A8DC60),
        //         and untouched v0.9.0 Helm Drake blue ally conversion!
        {
            struct AlignDiagSlot { Address ent; Address align; };
            struct TargetCdSlot
            {
                Address ent{};
                ULONGLONG nextTick{};
                Address lastTgt{};
                ULONGLONG lastTgtStartTick{};
                std::array<Address, 4> blackTgt{};
                std::array<ULONGLONG, 4> blackUntil{};
                std::size_t blackWriteIdx{};
            };
            static std::array<AlignDiagSlot, 32> s_alignDiagSlots{};
            static std::size_t s_alignDiagWriteIdx = 0;
            static int s_alignDiagLogs = 0;
            static std::array<TargetCdSlot, 32> s_targetCdSlots{};
            static std::size_t s_targetCdWriteIdx = 0;
            static int s_aiTgtLogsPit = 0;
            static int s_aiTgtLogsWorld = 0;
            static int s_aiTgtLogsSiege = 0;
            static bool s_srnSiegeCandLogged = false;
            static int s_srnSiegeBlkLogs = 0;
            static int s_annSiegeBlkLogs = 0;
            static Address s_lastDiagMgr = 0;

            if (curMgr != s_lastDiagMgr)
            {
                s_lastDiagMgr = curMgr;
                s_alignDiagSlots.fill({});
                s_alignDiagWriteIdx = 0;
                s_targetCdSlots.fill({});
                s_targetCdWriteIdx = 0;
                s_aiTgtLogsPit = 0;
                s_aiTgtLogsWorld = 0;
                s_aiTgtLogsSiege = 0;
                s_srnSiegeCandLogged = false;
                s_srnSiegeBlkLogs = 0;
                s_annSiegeBlkLogs = 0;
            }

            loadSpawnMgr();

            auto tryValidateLiveBoss = [&](Address ent, Address charRec, bool& outIsDead) -> bool
            {
                outIsDead = true;
                if (!ent || !FastPtrOk(reinterpret_cast<const void*>(ent)))
                    return false;
                __try
                {
                    const Address vt = *reinterpret_cast<const Address*>(ent);
                    if (!FastPtrOk(reinterpret_cast<const void*>(vt)) || (imgEnd > base && (vt < base || vt >= imgEnd)))
                        return false;
                    const Address cType = *reinterpret_cast<const Address*>(ent + 0x2B20);
                    if (g_tgRecords.charBalrog && charRec == g_tgRecords.charBalrog)
                    {
                        if (g_tgRecords.charTypeBalrog && cType != g_tgRecords.charTypeBalrog)
                            return false;
                    }
                    else if ((g_tgRecords.charBaranor && charRec == g_tgRecords.charBaranor) ||
                             (g_tgRecords.charIdril && charRec == g_tgRecords.charIdril) ||
                             (g_tgRecords.charCastamir && charRec == g_tgRecords.charCastamir))
                    {
                        if (g_tgRecords.charTypeBaranor && cType != g_tgRecords.charTypeBaranor)
                            return false;
                    }
                    else if (IsLeashableNazgulRecord(charRec))
                    {
                        if (g_tgRecords.charTypeNazgul && cType != g_tgRecords.charTypeNazgul)
                            return false;
                    }
                    const Address combatPtr = *reinterpret_cast<const Address*>(ent + 0x26A8);
                    if (!FastPtrOk(reinterpret_cast<const void*>(combatPtr)))
                        return false;
                    outIsDead = (*reinterpret_cast<const std::uint8_t*>(combatPtr + 0x4A0) != 0);
                    return true;
                }
                __except (EXCEPTION_EXECUTE_HANDLER)
                {
                    return false;
                }
            };

            auto isDuelistAlign = [&](Address al) -> bool
            {
                return al != 0 && (al == g_tgRecords.alignDuelistA ||
                                   al == g_tgRecords.alignDuelistB ||
                                   al == g_tgRecords.alignDuelistC);
            };

            auto isKnownHostileAlign = [&](Address al) -> bool
            {
                return al != 0 && (al == g_tgRecords.alignOrcFactionA ||
                                   al == g_tgRecords.alignOrcFactionABeast ||
                                   al == g_tgRecords.alignDlc3OrcFactionA ||
                                   al == g_tgRecords.alignEnemyAll ||
                                   al == g_tgRecords.alignFellBeast ||
                                   al == g_tgRecords.alignDamageWildBeasts);
            };

            auto isTrackedAlliedEntity = [&](Address cand) -> bool
            {
                for (const auto& be2 : bossSnapshot)
                {
                    if (be2.ent == cand)
                        return true;
                }
                return false;
            };

            auto setScriptedTargetSafe = [](Address npc, Address tgt, Address baseAddr) -> bool
            {
                __try
                {
                    auto fn = reinterpret_cast<void(__fastcall*)(void*, void*, bool)>(baseAddr + Rva::NpcSetCombatScriptedTarget);
                    fn(reinterpret_cast<void*>(npc), reinterpret_cast<void*>(tgt), true);
                    return true;
                }
                __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
            };

            Address liveHelmEnt = 0;
            std::vector<Address> staleToEvict;

            // Only validate/evict/inspect when AISpawnManager actually has live entities (avoids false eviction during loading screens!)
            if (spawnCount > 0)
            {
                for (const auto& be : bossSnapshot)
                {
                    if (!be.ent) continue;
                    Address liveEnt = be.ent;
                    if (FastPtrOk(reinterpret_cast<const void*>(be.fm)) && ((be.fm & 7u) == 0u))
                    {
                        Address fmEnt = 0;
                        if (TryReadDirectSafe(be.fm + FmOffset::SpawnedChar, fmEnt) && fmEnt != 0)
                            liveEnt = fmEnt;
                    }
                    // v0.9.7: Evict stale Fight Pit entity from s_cdSlots when the same FM respawns in Open World/Siege.
                    if (liveEnt != be.ent)
                        staleToEvict.push_back(be.ent);
                    bool isDead = true;
                    const bool inMgr = liveEnt && isEntInSpawnMgr(liveEnt);
                    const bool validLive = inMgr && tryValidateLiveBoss(liveEnt, be.charRec, isDead);
                    if (!validLive)
                    {
                        // Evict dead/recycled entity pointers immediately (zero UAF reads!)
                        if (be.ent && !isPairedTwin2Alive(be.ent))
                            staleToEvict.push_back(be.ent);
                        continue;
                    }

                    // 1. Safe entity-pointer + srcId registration ONLY for verified live entities!
                    RecordBossEntityType(liveEnt, be.charRec);
                    RecordBossSrcId(liveEnt, be.charRec);
                    if (g_tgRecords.charHelm && be.charRec == g_tgRecords.charHelm)
                        liveHelmEnt = liveEnt;

                    // 2. Read alignment/follower safely (v0.9.3: also check override slot 4 @ +0x2EE0 for Fight Pit!)
                    Address cAlign = 0, cAlignSlot4 = 0;
                    std::uint8_t isFol = 0, hasBrand = 0;
                    TryReadDirectSafe(liveEnt + 0x2410, cAlign);
                    TryReadDirectSafe(liveEnt + 0x2EE0, cAlignSlot4);
                    TryReadDirectSafe(liveEnt + 0x23B8, isFol);
                    TryReadDirectSafe(liveEnt + 0x2C04, hasBrand);
                    const Address effDuelAlign = isDuelistAlign(cAlign) ? cAlign : (isDuelistAlign(cAlignSlot4) ? cAlignSlot4 : 0);

                    // 3. Throttled [ALIGN-DBG] only on verified live entities (prints BOTH +0x2410 and slot4 +0x2EE0!)
                    if (s_alignDiagLogs < 24)
                    {
                        const bool isDuel = (effDuelAlign != 0);
                        AlignDiagSlot* slot = nullptr;
                        for (auto& ds : s_alignDiagSlots)
                        {
                            if (ds.ent == liveEnt) { slot = &ds; break; }
                        }
                        const bool changed = (!slot || slot->align != (cAlign ^ cAlignSlot4));
                        if (changed && (isDuel || slot != nullptr))
                        {
                            if (!slot)
                            {
                                slot = &s_alignDiagSlots[s_alignDiagWriteIdx++ % s_alignDiagSlots.size()];
                            }
                            slot->ent = liveEnt;
                            slot->align = (cAlign ^ cAlignSlot4);
                            ++s_alignDiagLogs;
                            CF_LOG_VERBOSE(
                                "Captain Forms: [ALIGN-DBG] ent=0x%llx boss=%s align=0x%llx (%s) slot4=0x%llx (%s) isFol=%u hasBrand=%u isDead=%u srcId=%u",
                                static_cast<unsigned long long>(liveEnt),
                                ReadRecordName(be.charRec).c_str(),
                                static_cast<unsigned long long>(cAlign),
                                ReadRecordName(cAlign).c_str(),
                                static_cast<unsigned long long>(cAlignSlot4),
                                ReadRecordName(cAlignSlot4).c_str(),
                                isFol, hasBrand, isDead ? 1u : 0u,
                                TryReadEntityAudioSrcIdSafe(liveEnt));
                        }
                        else if (!slot)
                        {
                            slot = &s_alignDiagSlots[s_alignDiagWriteIdx++ % s_alignDiagSlots.size()];
                            slot->ent = liveEnt;
                            slot->align = (cAlign ^ cAlignSlot4);
                        }
                    }

                    // v0.9.9: Picker-Rebuild (0x07D52B0 false->true) permanently removed!
                    // Proven in v0.9.8 that sub_102F0C / sub_440B24(char, 0) resets Ambush alignment & combat state,
                    // while Fight Pit, Ambushes, and Online Siege all work 100% natively without it.

                    // 5. Autonomous Target Acquisition (NPC::SetCombatScriptedTarget @ 0x1A8DC60)
                    //    Fixes Fight Pits, Ambushes, Graug/Beast Hunts, and Siege Capture Point A!
                    if (!isDead && !thronePaused && IsLeashableNazgulRecord(be.charRec) && !isEntityRetreating(liveEnt))
                    {
                        const bool isBossDuelist = (effDuelAlign != 0);
                        const bool isBossFriendly = (isFol != 0) || IsFriendlyAlignmentFast(cAlign);
                        if (isBossDuelist || isBossFriendly)
                        {
                            TargetCdSlot* tslot = nullptr;
                            for (auto& ts : s_targetCdSlots)
                            {
                                if (ts.ent == liveEnt) { tslot = &ts; break; }
                            }
                            if (!tslot)
                            {
                                tslot = &s_targetCdSlots[s_targetCdWriteIdx++ % s_targetCdSlots.size()];
                                *tslot = {};
                                tslot->ent = liveEnt;
                            }
                            // v0.14.13-dev: Idril (#10, owner=9) PT-BR combat voice trigger sampled on the 100ms fast tick
                            // ONLY when unmuted & off cooldown (0 overhead when muted/cooling down), plus immediate reset on unmute!
                            if (g_tgRecords.charIdril && be.charRec == g_tgRecords.charIdril && !isBossDuelist)
                            {
                                static ULONGLONG s_idVoxNextTick = 0;
                                static int s_idVoxLogs = 0;
                                if (g_idrilVoxResetPending.exchange(false, std::memory_order_acquire))
                                    s_idVoxNextTick = 0;
                                const ULONGLONG lastIdShwdnMs = g_lastIdrilShowdownMs.load(std::memory_order_acquire);
                                const bool idShwdnGuardActive = (lastIdShwdnMs != 0 && now >= lastIdShwdnMs && (now - lastIdShwdnMs) < 12000ULL);
                                if (!idShwdnGuardActive && now >= s_idVoxNextTick &&
                                    !g_muteAllBossVoices.load(std::memory_order_relaxed) &&
                                    !g_bossVoiceMuted[9].load(std::memory_order_relaxed))
                                {
                                    Address idCombObj = 0, idVt378 = 0;
                                    bool idHasAtk = false, idInSync = false;
                                    float ibx = 0.0f, iby = 0.0f, ibz = 0.0f, idQuat[4]{};
                                    const bool idOkInsp = TryInspectLiveBossCharSafe(liveEnt, base, imgEnd, isBossFriendly, idCombObj, idHasAtk, idInSync, idVt378, ibx, iby, ibz, idQuat, nullptr);
                                    if (idOkInsp && (idHasAtk || idInSync))
                                    {
                                        void* cachedSys = g_audioHookSys.load(std::memory_order_acquire);
                                        const Address idKey = g_tgRecords.bossVoiceKeys[13];
                                        const std::uint32_t idSrcId = TryReadEntityAudioSrcIdSafe(liveEnt);
                                        if (cachedSys && idKey && idSrcId && g_origDispatchAudioKey)
                                        {
                                            const float dvx = ibx - px, dvy = iby - py, dvz = ibz - pz;
                                            const float distPlSq = dvx * dvx + dvy * dvy + dvz * dvz;
                                            if (distPlSq <= 4500.0f * 4500.0f)
                                            {
                                                const ULONGLONG cdMs = siegeActive ? 14000ULL : 5000ULL;
                                                s_idVoxNextTick = now + cdMs;
                                                const bool dispatched = TryDispatchAudioKeySafe(cachedSys, idKey, idSrcId);
                                                if (s_idVoxLogs < 40)
                                                {
                                                    ++s_idVoxLogs;
                                                    CF_LOG_VERBOSE(
                                                        "Captain Forms: [IDRIL-VOX] mode=%s key=0x%llx srcId=%u dist=%.1fm cd=%llums ok=%d",
                                                        siegeActive ? "SIEGE" : "WORLD",
                                                        static_cast<unsigned long long>(idKey),
                                                        idSrcId,
                                                        std::sqrt(distPlSq) * 0.01f,
                                                        static_cast<unsigned long long>(cdMs),
                                                        dispatched ? 1 : 0);
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                            // v0.14.20: General Castamir (#11, owner=10) PT-BR combat voice trigger
                            // - Fight Pit: strictly 1 PIT-INTRO per liveEnt on 0x8EB00155 (>=3s post-spawn), then locked until >=8s & oppDist<=4.2m.
                            // - World/Siege: active attack/sync + engaged living hostile <=8.0m + player <=45m.
                            // - Natural cooldown for 4 lines: 9500ms (World/Pit), 15000ms (Siege). Zero overhead when muted/CD!
                            if (g_tgRecords.charCastamir && be.charRec == g_tgRecords.charCastamir)
                            {
                                static ULONGLONG s_casVoxNextTick = 0;
                                static int s_casVoxLogs = 0;
                                static Address s_casPitEnt = 0;
                                static ULONGLONG s_casPitSpawnMs = 0;
                                static Address s_casIntroFiredEnt = 0;
                                if (isBossDuelist)
                                {
                                    if (liveEnt != s_casPitEnt)
                                    {
                                        s_casPitEnt = liveEnt;
                                        s_casPitSpawnMs = now;
                                        if (s_casIntroFiredEnt == liveEnt)
                                            s_casIntroFiredEnt = 0;
                                    }
                                }
                                else if (s_casPitEnt != 0)
                                {
                                    s_casPitEnt = 0;
                                    s_casPitSpawnMs = 0;
                                    s_casIntroFiredEnt = 0;
                                }
                                if (g_castamirVoxResetPending.exchange(false, std::memory_order_acquire))
                                    s_casVoxNextTick = 0;
                                const bool casMutedNow = g_muteAllBossVoices.load(std::memory_order_relaxed) ||
                                    g_bossVoiceMuted[10].load(std::memory_order_relaxed);
                                const bool casOneShot = g_castamirPitIntroOneShotPending.exchange(false, std::memory_order_acquire);
                                const bool casIntroDelayOk = (!isBossDuelist || (s_casPitSpawnMs != 0 && now >= s_casPitSpawnMs && (now - s_casPitSpawnMs) >= 3000ULL));
                                if (casOneShot && !casMutedNow && isBossDuelist && casIntroDelayOk && s_casIntroFiredEnt != liveEnt)
                                {
                                    void* cachedSys = g_audioHookSys.load(std::memory_order_acquire);
                                    const Address casKey = g_tgRecords.bossVoiceKeys[14];
                                    const std::uint32_t casSrcId = TryReadEntityAudioSrcIdSafe(liveEnt);
                                    if (cachedSys && casKey && casSrcId && g_origDispatchAudioKey)
                                    {
                                        s_casIntroFiredEnt = liveEnt;
                                        s_casVoxNextTick = now + 9500ULL;
                                        const bool dispatched = TryDispatchAudioKeySafe(cachedSys, casKey, casSrcId);
                                        if (s_casVoxLogs < 40)
                                        {
                                            ++s_casVoxLogs;
                                            CF_LOG_VERBOSE(
                                                "Captain Forms: [CASTAMIR-VOX] mode=PIT-INTRO key=0x%llx srcId=%u cd=9500ms ok=%d",
                                                static_cast<unsigned long long>(casKey),
                                                casSrcId,
                                                dispatched ? 1 : 0);
                                        }
                                    }
                                }
                                else if (!casMutedNow && now >= s_casVoxNextTick)
                                {
                                    const ULONGLONG lastCasShwdnMs = g_lastCastamirShowdownMs.load(std::memory_order_acquire);
                                    const bool casShwdnGuardActive = (lastCasShwdnMs != 0 && now >= lastCasShwdnMs && (now - lastCasShwdnMs) < 12000ULL);
                                    const bool casPitDelayReady = (!isBossDuelist || (s_casPitSpawnMs != 0 && now >= s_casPitSpawnMs && (now - s_casPitSpawnMs) >= 8000ULL));
                                    if (!casShwdnGuardActive && casPitDelayReady)
                                    {
                                        Address casCombObj = 0, casVt378 = 0;
                                        bool casHasAtk = false, casInSync = false;
                                        float cbx = 0.0f, cby = 0.0f, cbz = 0.0f, casQuat[4]{};
                                        const bool casOkInsp = TryInspectLiveBossCharSafe(liveEnt, base, imgEnd, isBossFriendly, casCombObj, casHasAtk, casInSync, casVt378, cbx, cby, cbz, casQuat, nullptr);
                                        if (casOkInsp && (casHasAtk || casInSync))
                                        {
                                            const float dvx = cbx - px, dvy = cby - py, dvz = cbz - pz;
                                            const float distPlSq = dvx * dvx + dvy * dvy + dvz * dvz;
                                            if (distPlSq <= 4500.0f * 4500.0f)
                                            {
                                                const float maxHostileM = isBossDuelist ? 4.2f : 8.0f;
                                                const float maxHostileCmSq = (maxHostileM * 100.0f) * (maxHostileM * 100.0f);
                                                float nearestHostileSq = 1.0e30f;
                                                for (std::size_t ti = 0; ti < spawnCount; ++ti)
                                                {
                                                    Address cand = 0;
                                                    if (!TryReadAddressSafe(listBegin + ti * 0x40 + 0x20, cand) ||
                                                        !cand || cand == liveEnt || cand == playerEntity)
                                                        continue;
                                                    if (!FastPtrOk(reinterpret_cast<const void*>(cand)))
                                                        continue;
                                                    Address cVt = 0;
                                                    if (!TryReadDirectSafe(cand, cVt) || !FastPtrOk(reinterpret_cast<const void*>(cVt)) ||
                                                        (imgEnd > base && (cVt < base || cVt >= imgEnd)))
                                                        continue;
                                                    Address cCombat = 0;
                                                    if (!TryReadAddressSafe(cand + 0x26A8, cCombat) || !FastPtrOk(reinterpret_cast<const void*>(cCombat)))
                                                        continue;
                                                    std::uint8_t cDead = 1;
                                                    if (!TryReadDirectSafe(cCombat + 0x4A0, cDead) || cDead != 0)
                                                        continue;
                                                    Address tAlign = 0, tAlignSlot4 = 0;
                                                    std::uint8_t tFol = 0;
                                                    std::int32_t tRoster = -1;
                                                    TryReadDirectSafe(cand + 0x2410, tAlign);
                                                    TryReadDirectSafe(cand + 0x2EE0, tAlignSlot4);
                                                    TryReadDirectSafe(cand + 0x23B8, tFol);
                                                    TryReadDirectSafe(cand + 0x2710, tRoster);
                                                    const Address effTgtDuel = isDuelistAlign(tAlign) ? tAlign : (isDuelistAlign(tAlignSlot4) ? tAlignSlot4 : 0);
                                                    bool isHostile = false;
                                                    if (isBossDuelist)
                                                        isHostile = (effTgtDuel != 0 && effTgtDuel != effDuelAlign);
                                                    else if (tFol == 0 && !IsFriendlyAlignmentFast(tAlign) && !isTrackedAlliedEntity(cand))
                                                        isHostile = (isKnownHostileAlign(tAlign) || (tRoster != -1 && !isDuelistAlign(tAlign)));
                                                    if (!isHostile)
                                                        continue;
                                                    float tx = 0.0f, ty = 0.0f, tz = 0.0f;
                                                    if (!TryReadEntityPosSafe(cand, tx, ty, tz))
                                                        continue;
                                                    const float hdx = tx - cbx, hdy = ty - cby, hdz = tz - cbz;
                                                    const float hDistSq = hdx * hdx + hdy * hdy + hdz * hdz;
                                                    if (hDistSq < nearestHostileSq)
                                                        nearestHostileSq = hDistSq;
                                                    if (nearestHostileSq <= maxHostileCmSq)
                                                        break;
                                                }
                                                if (nearestHostileSq <= maxHostileCmSq)
                                                {
                                                    void* cachedSys = g_audioHookSys.load(std::memory_order_acquire);
                                                    const Address casKey = g_tgRecords.bossVoiceKeys[14];
                                                    const std::uint32_t casSrcId = TryReadEntityAudioSrcIdSafe(liveEnt);
                                                    if (cachedSys && casKey && casSrcId && g_origDispatchAudioKey)
                                                    {
                                                        const ULONGLONG cdMs = siegeActive ? 15000ULL : 9500ULL;
                                                        s_casVoxNextTick = now + cdMs;
                                                        const bool dispatched = TryDispatchAudioKeySafe(cachedSys, casKey, casSrcId);
                                                        if (s_casVoxLogs < 40)
                                                        {
                                                            ++s_casVoxLogs;
                                                            CF_LOG_VERBOSE(
                                                                "Captain Forms: [CASTAMIR-VOX] mode=%s key=0x%llx srcId=%u dist=%.1fm oppDist=%.1fm cd=%llums ok=%d",
                                                                isBossDuelist ? "PIT" : (siegeActive ? "SIEGE" : "WORLD"),
                                                                static_cast<unsigned long long>(casKey),
                                                                casSrcId,
                                                                std::sqrt(distPlSq) * 0.01f,
                                                                std::sqrt(nearestHostileSq) * 0.01f,
                                                                static_cast<unsigned long long>(cdMs),
                                                                dispatched ? 1 : 0);
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                            if (now >= tslot->nextTick)
                            {
                                tslot->nextTick = now + 1000ULL;

                                Address bCombatObj = 0, bVt378 = 0;
                                bool bHasAtk = false, bInSync = false;
                                float bx = 0.0f, by = 0.0f, bz = 0.0f, bQuat[4]{};
                                const bool okInsp = isBossDuelist
                                    ? TryReadEntityPosSafe(liveEnt, bx, by, bz)
                                    : TryInspectLiveBossCharSafe(liveEnt, base, imgEnd, isBossFriendly, bCombatObj, bHasAtk, bInSync, bVt378, bx, by, bz, bQuat, nullptr);

                                if (g_tgRecords.charSauronWar && be.charRec == g_tgRecords.charSauronWar)
                                {
                                    static Address s_srnDbgEnt = 0;
                                    static int s_srnDbgCount = 0;
                                    if (liveEnt != s_srnDbgEnt)
                                    {
                                        s_srnDbgEnt = liveEnt;
                                        s_srnDbgCount = 0;
                                    }
                                    if (s_srnDbgCount < 6)
                                    {
                                        ++s_srnDbgCount;
                                        CF_LOG_VERBOSE(
                                            "Captain Forms: [SAURON-DBG] ent=0x%llx cAlign=%s(0x%llx) slot4=%s(0x%llx) isFol=%u bHasAtk=%d bInSync=%d okInsp=%d",
                                            static_cast<unsigned long long>(liveEnt),
                                            cAlign ? ReadRecordName(cAlign).c_str() : "null",
                                            static_cast<unsigned long long>(cAlign),
                                            cAlignSlot4 ? ReadRecordName(cAlignSlot4).c_str() : "null",
                                            static_cast<unsigned long long>(cAlignSlot4),
                                            static_cast<unsigned>(isFol),
                                            bHasAtk ? 1 : 0,
                                            bInSync ? 1 : 0,
                                            okInsp ? 1 : 0);
                                    }
                                }

                                const bool isBaranorDbg = (g_tgRecords.charBaranor && be.charRec == g_tgRecords.charBaranor);
                                if (isBaranorDbg)
                                {
                                    static ULONGLONG s_barPitLastTick = 0;
                                    static int s_barPitLogs = 0;
                                    if (s_barPitLogs < 40 && (now - s_barPitLastTick >= 2500ULL) && (effDuelAlign != 0 || !siegeActive))
                                    {
                                        s_barPitLastTick = now;
                                        ++s_barPitLogs;
                                        CF_LOG_VERBOSE(
                                            "Captain Forms: [BARANOR-PIT] ent=0x%llx cAlign=%s(0x%llx) slot4=%s(0x%llx) isFol=%u effDuel=%s(0x%llx) bHasAtk=%d bInSync=%d okInsp=%d",
                                            static_cast<unsigned long long>(liveEnt),
                                            cAlign ? ReadRecordName(cAlign).c_str() : "null",
                                            static_cast<unsigned long long>(cAlign),
                                            cAlignSlot4 ? ReadRecordName(cAlignSlot4).c_str() : "null",
                                            static_cast<unsigned long long>(cAlignSlot4),
                                            static_cast<unsigned>(isFol),
                                            effDuelAlign ? ReadRecordName(effDuelAlign).c_str() : "none",
                                            static_cast<unsigned long long>(effDuelAlign),
                                            bHasAtk ? 1 : 0,
                                            bInSync ? 1 : 0,
                                            okInsp ? 1 : 0);
                                    }
                                    // v0.14.12-dev Option B scalable PT-BR combat voice trigger (ZERO 0x006, 0 new hooks!):
                                    // Suppresses combat VO during Fight Pit intro (isBossDuelist && !bHasAtk && !bInSync)
                                    // and for 12s after any [BARANOR-SHWDN] trigger so it never steals Showdown priority.
                                    static ULONGLONG s_barVoxNextTick = 0;
                                    static int s_barVoxLogs = 0;
                                    const ULONGLONG lastShwdnMs = g_lastBaranorShowdownMs.load(std::memory_order_acquire);
                                    const bool shwdnGuardActive = (lastShwdnMs != 0 && now >= lastShwdnMs && (now - lastShwdnMs) < 12000ULL);
                                    const bool pitIntroBlocked = (isBossDuelist && !bHasAtk && !bInSync);
                                    const bool barVoxCombatActive = okInsp && !shwdnGuardActive && !pitIntroBlocked && (bHasAtk || bInSync);
                                    if (barVoxCombatActive && now >= s_barVoxNextTick &&
                                        !g_muteAllBossVoices.load(std::memory_order_relaxed) &&
                                        !g_bossVoiceMuted[8].load(std::memory_order_relaxed))
                                    {
                                        void* cachedSys = g_audioHookSys.load(std::memory_order_acquire);
                                        const Address barKey = g_tgRecords.bossVoiceKeys[12];
                                        const std::uint32_t barSrcId = TryReadEntityAudioSrcIdSafe(liveEnt);
                                        if (cachedSys && barKey && barSrcId && g_origDispatchAudioKey)
                                        {
                                            const float dvx = bx - px, dvy = by - py, dvz = bz - pz;
                                            const float distPlSq = dvx * dvx + dvy * dvy + dvz * dvz;
                                            if (distPlSq <= 4500.0f * 4500.0f)
                                            {
                                                const ULONGLONG cdMs = siegeActive ? 14000ULL : 5000ULL;
                                                s_barVoxNextTick = now + cdMs;
                                                const bool dispatched = TryDispatchAudioKeySafe(cachedSys, barKey, barSrcId);
                                                if (s_barVoxLogs < 40)
                                                {
                                                    ++s_barVoxLogs;
                                                    CF_LOG_VERBOSE(
                                                        "Captain Forms: [BARANOR-VOX] mode=%s key=0x%llx srcId=%u dist=%.1fm cd=%llums ok=%d",
                                                        isBossDuelist ? "PIT" : (siegeActive ? "SIEGE" : "WORLD"),
                                                        static_cast<unsigned long long>(barKey),
                                                        barSrcId,
                                                        std::sqrt(distPlSq) * 0.01f,
                                                        static_cast<unsigned long long>(cdMs),
                                                        dispatched ? 1 : 0);
                                                }
                                            }
                                        }
                                    }
                                }
                                const bool isAnnatarEnt = (g_tgRecords.charAnnatar && be.charRec == g_tgRecords.charAnnatar);
                                const bool isSauronSiege = (siegeActive && !isBossDuelist &&
                                    ((g_tgRecords.charSauronWar && be.charRec == g_tgRecords.charSauronWar) || isAnnatarEnt));
                                if (okInsp && (bHasAtk || bInSync))
                                {
                                    tslot->lastTgt = 0;
                                    tslot->lastTgtStartTick = 0;
                                }
                                if (okInsp && !bHasAtk && !bInSync)
                                {
                                    // v0.12.0-dev: If Sauron/Annatar stays stuck (bHasAtk=0) on the same target for ~4s in Siege,
                                    //              blacklist it for ~9s (log capped at 20 lines/siege each).
                                    if (isSauronSiege && tslot->lastTgt != 0 && tslot->lastTgtStartTick != 0 && (now - tslot->lastTgtStartTick >= 4000ULL))
                                    {
                                        const std::size_t bi = tslot->blackWriteIdx++ % tslot->blackTgt.size();
                                        tslot->blackTgt[bi] = tslot->lastTgt;
                                        tslot->blackUntil[bi] = now + 9000ULL;
                                        int& blkCnt = isAnnatarEnt ? s_annSiegeBlkLogs : s_srnSiegeBlkLogs;
                                        if (blkCnt < 20)
                                        {
                                            ++blkCnt;
                                            CF_LOG_VERBOSE(
                                                "Captain Forms: [%s] stuck tgt=0x%llx for 4s (bHasAtk=0), blacklisted 9s",
                                                isAnnatarEnt ? "ANNATAR-TGT-BLK" : "SAURON-TGT-BLK",
                                                static_cast<unsigned long long>(tslot->lastTgt));
                                        }
                                        tslot->lastTgt = 0;
                                        tslot->lastTgtStartTick = 0;
                                    }

                                    struct CandLogEntry { Address ent; Address align; std::int32_t roster; float distM; };
                                    std::array<CandLogEntry, 5> topCands{};
                                    std::size_t topCandCount = 0;
                                    const bool wantCandLog = (isSauronSiege && !s_srnSiegeCandLogged);

                                    Address bestTgt = 0;
                                    float bestScore = 1.0e18f;
                                    float bestDistM = 0.0f;
                                    Address bestAlign = 0;
                                    std::int32_t bestRoster = -1;
                                    constexpr float kMaxBossRangeSq = 3500.0f * 3500.0f;
                                    constexpr float kMaxPlayerRangeSq = 3200.0f * 3200.0f;

                                    for (std::size_t ti = 0; ti < spawnCount; ++ti)
                                    {
                                        Address cand = 0;
                                        if (!TryReadAddressSafe(listBegin + ti * 0x40 + 0x20, cand) ||
                                            !cand || cand == liveEnt || cand == playerEntity)
                                            continue;
                                        if (!FastPtrOk(reinterpret_cast<const void*>(cand)))
                                            continue;
                                        Address cVt = 0;
                                        if (!TryReadDirectSafe(cand, cVt) || !FastPtrOk(reinterpret_cast<const void*>(cVt)) ||
                                            (imgEnd > base && (cVt < base || cVt >= imgEnd)))
                                            continue;
                                        Address cCombat = 0;
                                        if (!TryReadAddressSafe(cand + 0x26A8, cCombat) || !FastPtrOk(reinterpret_cast<const void*>(cCombat)))
                                            continue;
                                        std::uint8_t cDead = 1;
                                        if (!TryReadDirectSafe(cCombat + 0x4A0, cDead) || cDead != 0)
                                            continue;

                                        Address tAlign = 0, tAlignSlot4 = 0;
                                        std::uint8_t tFol = 0;
                                        std::int32_t tRoster = -1;
                                        TryReadDirectSafe(cand + 0x2410, tAlign);
                                        TryReadDirectSafe(cand + 0x2EE0, tAlignSlot4);
                                        TryReadDirectSafe(cand + 0x23B8, tFol);
                                        TryReadDirectSafe(cand + 0x2710, tRoster);
                                        const Address effTgtDuelAlign = isDuelistAlign(tAlign) ? tAlign : (isDuelistAlign(tAlignSlot4) ? tAlignSlot4 : 0);

                                        bool isHostile = false;
                                        if (isBossDuelist)
                                        {
                                            isHostile = (effTgtDuelAlign != 0) && (effTgtDuelAlign != effDuelAlign);
                                        }
                                        else
                                        {
                                            if (tFol == 0 && !IsFriendlyAlignmentFast(tAlign) && !isTrackedAlliedEntity(cand))
                                            {
                                                if (isKnownHostileAlign(tAlign) || (tRoster != -1 && !isDuelistAlign(tAlign)))
                                                    isHostile = true;
                                            }
                                        }
                                        if (!isHostile)
                                            continue;

                                        float tx = 0.0f, ty = 0.0f, tz = 0.0f;
                                        if (!TryReadEntityPosSafe(cand, tx, ty, tz))
                                            continue;
                                        const float dbx = tx - bx, dby = ty - by, dbz = tz - bz;
                                        const float distBossSq = dbx * dbx + dby * dby + dbz * dbz;
                                        const float dpx = tx - px, dpy = ty - py, dpz = tz - pz;
                                        const float distPlSq = dpx * dpx + dpy * dpy + dpz * dpz;
                                        const float distCm = std::sqrt(distBossSq);

                                        if (wantCandLog)
                                        {
                                            const float distM = distCm * 0.01f;
                                            if (topCandCount < topCands.size() || distM < topCands[topCandCount - 1].distM)
                                            {
                                                std::size_t ins = (topCandCount < topCands.size()) ? topCandCount++ : (topCands.size() - 1);
                                                while (ins > 0 && distM < topCands[ins - 1].distM)
                                                {
                                                    topCands[ins] = topCands[ins - 1];
                                                    --ins;
                                                }
                                                topCands[ins] = { cand, tAlign, tRoster, distM };
                                            }
                                        }

                                        // v0.11.5-dev: For Sauron in Online Siege, strictly cap range at 35m from Sauron
                                        //              (prevents turning back to chase 49.7m enemies behind walls/gates!)
                                        if (isSauronSiege)
                                        {
                                            if (distBossSq > kMaxBossRangeSq)
                                                continue;
                                            bool isBlacklisted = false;
                                            for (std::size_t bi = 0; bi < tslot->blackTgt.size(); ++bi)
                                            {
                                                if (tslot->blackTgt[bi] == cand && now < tslot->blackUntil[bi])
                                                {
                                                    isBlacklisted = true;
                                                    break;
                                                }
                                            }
                                            if (isBlacklisted)
                                                continue;
                                        }
                                        else if (distBossSq > kMaxBossRangeSq && (!siegeActive || distPlSq > kMaxPlayerRangeSq))
                                        {
                                            continue;
                                        }

                                        float score = distCm - ((tRoster != -1) ? 1500.0f : 0.0f);
                                        if (isSauronSiege)
                                        {
                                            // Strong priority for defending Captains (tRoster != -1) & penalize non-captain Beasts
                                            score = distCm - ((tRoster != -1) ? 2500.0f : 0.0f);
                                            if (tRoster == -1 && tAlign == g_tgRecords.alignOrcFactionABeast)
                                                score += 1000.0f;
                                        }
                                        if (score < bestScore)
                                        {
                                            bestScore = score;
                                            bestTgt = cand;
                                            bestDistM = distCm * 0.01f;
                                            bestAlign = tAlign;
                                            bestRoster = tRoster;
                                        }
                                    }

                                    if (wantCandLog && topCandCount > 0)
                                    {
                                        s_srnSiegeCandLogged = true;
                                        char cbuf[512]{};
                                        int cpos = std::snprintf(cbuf, sizeof(cbuf), "Captain Forms: [SAURON-TGT-CAND]");
                                        for (std::size_t ci = 0; ci < topCandCount && cpos < static_cast<int>(sizeof(cbuf)) - 80; ++ci)
                                        {
                                            cpos += std::snprintf(cbuf + cpos, sizeof(cbuf) - static_cast<std::size_t>(cpos),
                                                " [%zu:0x%llx align=%s r=%d %.1fm]",
                                                ci,
                                                static_cast<unsigned long long>(topCands[ci].ent),
                                                topCands[ci].align ? ReadRecordName(topCands[ci].align).c_str() : "null",
                                                topCands[ci].roster,
                                                topCands[ci].distM);
                                        }
                                        CF_LOG_VERBOSE("%s", cbuf);
                                    }

                                    if (bestTgt)
                                    {
                                        const bool okTgt = setScriptedTargetSafe(liveEnt, bestTgt, base);
                                        if (isSauronSiege && okTgt)
                                        {
                                            if (tslot->lastTgt != bestTgt)
                                            {
                                                tslot->lastTgt = bestTgt;
                                                tslot->lastTgtStartTick = now;
                                            }
                                        }
                                        int& modeLogCnt = isBossDuelist ? s_aiTgtLogsPit : (siegeActive ? s_aiTgtLogsSiege : s_aiTgtLogsWorld);
                                        if (modeLogCnt < 20)
                                        {
                                            ++modeLogCnt;
                                            CF_LOG_VERBOSE(
                                                "Captain Forms: [AI-TGT] mode=%s boss=%s(0x%llx) -> tgt=0x%llx(r=%d align=%s dist=%.1fm) ok=%d",
                                                isBossDuelist ? "PIT" : (siegeActive ? "SIEGE" : "WORLD"),
                                                ReadRecordName(be.charRec).c_str(),
                                                static_cast<unsigned long long>(liveEnt),
                                                static_cast<unsigned long long>(bestTgt),
                                                bestRoster,
                                                ReadRecordName(bestAlign).c_str(),
                                                bestDistM,
                                                okTgt ? 1 : 0);
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                if (!staleToEvict.empty())
                {
                    for (Address deadEnt : staleToEvict)
                    {
                        ClearFastTrackingForEntity(deadEnt);
                        for (auto& ds : s_alignDiagSlots)
                            if (ds.ent == deadEnt) ds = {};
                        for (auto& ts : s_targetCdSlots)
                            if (ts.ent == deadEnt) ts = {};
                        for (auto& cs : s_cdSlots)
                            if (cs.ent == deadEnt) cs = {};
                    }
                    std::lock_guard<std::mutex> lock(g_wkTrackMutex);
                    for (auto& entry : g_trackedBossEntities)
                    {
                        for (Address deadEnt : staleToEvict)
                        {
                            if (entry.ent == deadEnt)
                                entry = {};
                        }
                    }
                }
            }

            if (liveHelmEnt && g_tgRecords.charTypeFellBeast)
            {
                static std::array<Address, 16> s_fixedDrakes{};
                static std::size_t s_fixedDrakeIdx = 0;
                static std::array<Address, 16> s_dbgDrakes{};
                static std::size_t s_dbgDrakeIdx = 0;
                static int s_drakeDbgLogs = 0;

                auto hasAddr = [](const std::array<Address, 16>& arr, Address v) -> bool
                {
                    for (Address x : arr) if (x == v) return true;
                    return false;
                };
                auto readDrakeState = [](Address ent, Address& leaderOut, Address& alignOut, std::uint8_t& isFolOut, std::uint8_t& hasBrandOut, std::uint8_t& unk2ddfOut, std::uint8_t& brandActOut, Address baseAddr)
                {
                    leaderOut = 0; alignOut = 0; isFolOut = 0; hasBrandOut = 0; unk2ddfOut = 0; brandActOut = 0;
                    __try
                    {
                        alignOut = *reinterpret_cast<const Address*>(ent + 0x2410);
                        isFolOut = *reinterpret_cast<const std::uint8_t*>(ent + 0x23B8);
                        hasBrandOut = *reinterpret_cast<const std::uint8_t*>(ent + 0x2C04);
                        unk2ddfOut = *reinterpret_cast<const std::uint8_t*>(ent + 0x2DDF);
                        const Address combatPtr = *reinterpret_cast<const Address*>(ent + 0x26A8);
                        if (FastPtrOk(reinterpret_cast<const void*>(combatPtr)))
                            brandActOut = *reinterpret_cast<const std::uint8_t*>(combatPtr + 0x4A0);
                        auto fnLeader = reinterpret_cast<void*(__fastcall*)(void*)>(baseAddr + Rva::NpcGetLeader);
                        leaderOut = reinterpret_cast<Address>(fnLeader(reinterpret_cast<void*>(ent)));
                    }
                    __except (EXCEPTION_EXECUTE_HANDLER) {}
                };
                auto convertDrakeAllySafe = [](Address ent, Address targetAlign, Address baseAddr, std::uint8_t isFol, Address cAlign, std::uint8_t hasBrand, std::uint8_t unk2ddf, std::uint8_t brandAct) -> bool
                {
                    __try
                    {
                        if (isFol == 0)
                        {
                            auto fnSetFol = reinterpret_cast<void(__fastcall*)(void*, bool)>(baseAddr + Rva::CharSetIsPlayerFollower);
                            fnSetFol(reinterpret_cast<void*>(ent), true);
                        }
                        if (targetAlign && cAlign != targetAlign && brandAct == 0)
                        {
                            auto fnSetAlign = reinterpret_cast<void(__fastcall*)(void*, void*)>(baseAddr + Rva::NpcSetAlignment);
                            fnSetAlign(reinterpret_cast<void*>(ent), reinterpret_cast<void*>(targetAlign));
                        }
                        if (brandAct == 0 && (hasBrand != 0 || unk2ddf != 0))
                        {
                            auto fnBrand = reinterpret_cast<void(__fastcall*)(void*)>(baseAddr + Rva::NpcActivateBrand);
                            fnBrand(reinterpret_cast<void*>(ent));
                        }
                        return true;
                    }
                    __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
                };

                loadSpawnMgr();
                for (std::size_t i = 0; i < spawnCount; ++i)
                {
                    Address mgrEnt = 0;
                    if (!TryReadAddressSafe(listBegin + i * 0x40 + 0x20, mgrEnt) || !mgrEnt || mgrEnt == playerEntity)
                        continue;
                    if (!FastPtrOk(reinterpret_cast<const void*>(mgrEnt)))
                        continue;
                    std::int32_t rosterIdx = 0;
                    Address cType = 0;
                    if (!TryReadDirectSafe(mgrEnt + 0x2710, rosterIdx) || rosterIdx != -1)
                        continue;
                    if (!TryReadDirectSafe(mgrEnt + 0x2B20, cType) || cType != g_tgRecords.charTypeFellBeast)
                        continue;

                    Address leader = 0, cAlign = 0;
                    std::uint8_t isFol = 0, hasBrand = 0, unk2ddf = 0, brandAct = 0;
                    readDrakeState(mgrEnt, leader, cAlign, isFol, hasBrand, unk2ddf, brandAct, base);

                    if (s_drakeDbgLogs < 12 && !hasAddr(s_dbgDrakes, mgrEnt))
                    {
                        s_dbgDrakes[s_dbgDrakeIdx++ % s_dbgDrakes.size()] = mgrEnt;
                        ++s_drakeDbgLogs;
                        CF_LOG_VERBOSE(
                            "Captain Forms: [DRAKE-DBG] ent=0x%llx helm=0x%llx leader=0x%llx align=0x%llx (%s) isFol=%u hasBrand=%u u2ddf=%u brandAct=%u",
                            static_cast<unsigned long long>(mgrEnt),
                            static_cast<unsigned long long>(liveHelmEnt),
                            static_cast<unsigned long long>(leader),
                            static_cast<unsigned long long>(cAlign),
                            ReadRecordName(cAlign).c_str(),
                            isFol, hasBrand, unk2ddf, brandAct);
                    }

                    const bool isHelmDrake =
                        (leader != 0 && leader == liveHelmEnt) ||
                        (leader != 0 && leader == playerEntity && g_tgRecords.alignBuddyFollowerBeast && cAlign == g_tgRecords.alignBuddyFollowerBeast) ||
                        (g_tgRecords.alignPlayerFollowerBeast && cAlign == g_tgRecords.alignPlayerFollowerBeast && (isFol == 0 || brandAct == 0));

                    if (isHelmDrake && !hasAddr(s_fixedDrakes, mgrEnt) &&
                        (isFol == 0 || (g_tgRecords.alignPlayerFollowerBeast && cAlign != g_tgRecords.alignPlayerFollowerBeast) || brandAct == 0))
                    {
                        const bool okConv = convertDrakeAllySafe(mgrEnt, g_tgRecords.alignPlayerFollowerBeast, base, isFol, cAlign, hasBrand, unk2ddf, brandAct);
                        Address leader2 = 0, cAlign2 = 0;
                        std::uint8_t isFol2 = 0, hasBrand2 = 0, unk2ddf2 = 0, brandAct2 = 0;
                        readDrakeState(mgrEnt, leader2, cAlign2, isFol2, hasBrand2, unk2ddf2, brandAct2, base);
                        s_fixedDrakes[s_fixedDrakeIdx++ % s_fixedDrakes.size()] = mgrEnt;
                        CF_LOG_VERBOSE(
                            "Captain Forms: [DRAKE-FIX] ent=0x%llx ok=%d before(isFol=%u align=0x%llx brand=%u) after(isFol=%u align=0x%llx brand=%u)",
                            static_cast<unsigned long long>(mgrEnt),
                            okConv ? 1 : 0,
                            isFol, static_cast<unsigned long long>(cAlign), brandAct,
                            isFol2, static_cast<unsigned long long>(cAlign2), brandAct2);
                    }
                }
            }
        }

        auto findOrAllocSlot = [&](Address ent, std::uint32_t defaultAngleStep) -> TpCooldownSlot*
        {
            for (auto& s : s_cdSlots)
            {
                if (s.ent == ent)
                    return &s;
            }
            TpCooldownSlot* slot = &s_cdSlots[s_cdWriteIdx % s_cdSlots.size()];
            *slot = { ent, 0ULL, 0u, defaultAngleStep, 0u, 0u, -1.0f, "new" };
            ++s_cdWriteIdx;
            return slot;
        };

        Address bestCh = 0;
        Address bestCombatObj = 0;
        bool bestHasActiveAtk = false;
        float bestCx = 0.0f, bestCz = 0.0f;
        float bestQuat[4]{ 0.0f, 0.0f, 0.0f, 1.0f };
        TpCooldownSlot* bestMatchedSlot = nullptr;
        std::size_t bestIdx = 0;

        // v0.14.14-dev: Auto-Leash teleport gate moved here so disabling Auto-Leash ONLY pauses 0x41B6B4 teleports!
        if (!Settings::autoTeleportEnabled)
            return;

        // Strict Round-Robin scan: prevents Head-of-Line Blocking when the farthest Witch-king hits a wall!
        for (std::size_t off = 0; off < bossSnapshot.size(); ++off)
        {
            const std::size_t idx = (s_rrCursor + off) % bossSnapshot.size();
            const auto& entry = bossSnapshot[idx];
            if (!IsAutoTeleportEligibleBoss(entry.charRec))
                continue;

            // v0.8.8 / v0.14.14-dev: Outside real Siege (unless ForceSiegeLeash override is enabled),
            // leash ONLY the player's actual assigned Bodyguard (never Nemesis Mission allies!).
            if (!siegeActive && !Settings::forceSiegeLeash)
            {
                Address checkFm = entry.fm;
                if (!checkFm && entry.charRec == g_tgRecords.charTwin2)
                {
                    for (const auto& p : pairedSnapshot)
                    {
                        if (p.twin2 == entry.ent && p.twin1)
                        {
                            for (const auto& b2 : bossSnapshot)
                            {
                                if (b2.ent == p.twin1 && b2.fm) { checkFm = b2.fm; break; }
                            }
                            break;
                        }
                    }
                }
                auto fnGetBgSlotL = ResolveFn<std::int32_t(__fastcall*)(void*)>(Rva::GetBodyguardSlot);
                auto fnGetFlagL = ResolveFn<bool(__fastcall*)(void*, std::uint32_t)>(Rva::GetFlagBit);
                const bool isBg = checkFm && FastPtrOk(reinterpret_cast<const void*>(checkFm)) && ((checkFm & 7u) == 0u) &&
                    fnGetBgSlotL && fnGetFlagL &&
                    fnGetFlagL(reinterpret_cast<void*>(checkFm), 29) &&
                    (fnGetBgSlotL(reinterpret_cast<void*>(checkFm)) >= 0);
                if (!isBg)
                    continue;
            }

            bool fmFollowerHint = false;
            Address ch = entry.ent;
            if (FastPtrOk(reinterpret_cast<const void*>(entry.fm)) && ((entry.fm & 7u) == 0u))
            {
                Address liveFmEnt = 0;
                if (TryReadDirectSafe(entry.fm + FmOffset::SpawnedChar, liveFmEnt) && liveFmEnt != 0)
                    ch = liveFmEnt;
                std::uint64_t fmFlags = 0;
                if (TryReadDirectSafe(entry.fm + FmOffset::Flags, fmFlags))
                    fmFollowerHint = ((fmFlags & (1ULL << 27)) != 0);
            }
            if (!ch || ch == playerEntity)
                continue;

            TpCooldownSlot* slot = findOrAllocSlot(ch, static_cast<std::uint32_t>(idx % 8));
            const bool onCooldown = (now < slot->nextAllowedTick);
            if (onCooldown && !wantTelDump)
                continue;

            // v0.9.5: Pause bodyguard leash during Fight Pit duels (checks both +0x2410 and slot4 +0x2EE0).
            {
                Address lAlign = 0, lAlignSlot4 = 0;
                TryReadDirectSafe(ch + 0x2410, lAlign);
                TryReadDirectSafe(ch + 0x2EE0, lAlignSlot4);
                const bool isLeashDuel =
                    (lAlign != 0 && (lAlign == g_tgRecords.alignDuelistA ||
                                     lAlign == g_tgRecords.alignDuelistB ||
                                     lAlign == g_tgRecords.alignDuelistC)) ||
                    (lAlignSlot4 != 0 && (lAlignSlot4 == g_tgRecords.alignDuelistA ||
                                          lAlignSlot4 == g_tgRecords.alignDuelistB ||
                                          lAlignSlot4 == g_tgRecords.alignDuelistC));
                if (!siegeActive && isLeashDuel)
                {
                    slot->lastReason = "pitPause";
                    continue;
                }
            }

            if (isEntityRetreating(ch))
            {
                slot->lastReason = "retreat";
                continue;
            }
            if (isPairedTwin1Retreating(ch))
            {
                slot->lastReason = "retreatT1";
                continue;
            }
            if (thronePaused)
            {
                slot->lastReason = "throne";
                continue;
            }
            if (!isEntInSpawnMgr(ch) && !isPairedTwin2Alive(ch))
            {
                slot->lastReason = "noMgr";
                continue;
            }

            Address combatObj = 0, vt378Rva = 0;
            bool hasActiveAtk = false;
            bool inSyncedAct = false;
            float cx = 0.0f, cy = 0.0f, cz = 0.0f;
            float cQuat[4]{ 0.0f, 0.0f, 0.0f, 1.0f };
            const char* inspectReason = "ok";
            if (!TryInspectLiveBossCharSafe(ch, base, imgEnd, fmFollowerHint, combatObj, hasActiveAtk, inSyncedAct, vt378Rva, cx, cy, cz, cQuat, &inspectReason))
            {
                slot->lastReason = inspectReason;
                continue;
            }

            const float dx = cx - px;
            const float dy = cy - py;
            const float dz = cz - pz;
            const float distSq = dx * dx + dy * dy + dz * dz;
            slot->lastDistM = std::sqrt(distSq) * 0.01f;

            if (inSyncedAct)
            {
                slot->lastReason = "sync";
                continue;
            }
            if (distSq <= maxDistSq)
            {
                slot->lastReason = "inRng";
                continue;
            }
            if (distSq >= kMaxSanityDistSq)
            {
                slot->lastReason = "farCap";
                continue;
            }
            if (onCooldown)
            {
                slot->lastReason = (slot->failCount > 0u) ? "cdFail" : "cdOk";
                continue;
            }

            if (!bestCh)
            {
                bestCh = ch;
                bestCombatObj = combatObj;
                bestHasActiveAtk = hasActiveAtk;
                bestCx = cx;
                bestCz = cz;
                bestMatchedSlot = slot;
                bestIdx = idx;
                for (int k = 0; k < 4; ++k)
                    bestQuat[k] = cQuat[k];
                if (!wantTelDump)
                    break;
            }
            else
            {
                slot->lastReason = "queued";
            }
        }

        if (bestCh && bestMatchedSlot)
        {
            s_rrCursor = (bestIdx + 1) % bossSnapshot.size();
            const Address aiTpFnAddr = base + Rva::AiNpcTeleport;
            const Address endAtkFnAddr = base + Rva::EndActiveAttack;
            const std::size_t ringIdx = s_angleCounter++;
            const std::uint32_t curFails = bestMatchedSlot->failCount;
            const std::uint32_t curAngleStep = bestMatchedSlot->angleStep;
            const float ang = kSpreadAngles[curAngleStep % 8];
            const float ringDistCm = (curFails >= 3u)
                ? 175.0f
                : ((curFails > 0u) ? 350.0f : (550.0f + static_cast<float>(ringIdx % 3) * 50.0f));
            const float targetPos[3] = {
                px + std::cos(ang) * ringDistCm,
                py + 50.0f,
                pz + std::sin(ang) * ringDistCm
            };

            // Strictly AT MOST 1 call to 0x41B6B4 per 200ms global window (smooth staggered arrival, zero stutter!)
            const bool callOk = TryTeleportAiCharacterSafe(
                bestCh,
                bestCombatObj,
                bestHasActiveAtk ? endAtkFnAddr : 0,
                aiTpFnAddr,
                targetPos,
                bestQuat);
            s_lastAnyTpTick = now;

            bool movedOk = false;
            if (callOk)
            {
                float nx = 0.0f, ny = 0.0f, nz = 0.0f;
                if (TryReadEntityPosSafe(bestCh, nx, ny, nz))
                {
                    const float postDx = nx - px;
                    const float postDz = nz - pz;
                    const float postDistSq = postDx * postDx + postDz * postDz;
                    const float movedDx = nx - bestCx;
                    const float movedDz = nz - bestCz;
                    const float movedSq = movedDx * movedDx + movedDz * movedDz;
                    movedOk = (postDistSq <= (1400.0f * 1400.0f) || movedSq >= (400.0f * 400.0f));
                    bestMatchedSlot->lastDistM = std::sqrt(postDistSq + (ny - py) * (ny - py)) * 0.01f;
                }
            }

            if (movedOk)
            {
                bestMatchedSlot->nextAllowedTick = now + 2400ULL;
                bestMatchedSlot->failCount = 0u;
                ++bestMatchedSlot->okTotal;
                bestMatchedSlot->lastReason = "tpOK";
            }
            else
            {
                const std::uint32_t nextFails = (curFails < 100u) ? (curFails + 1u) : 100u;
                const std::uint32_t rotDelta = ((curFails & 1u) == 0u) ? 2u : 3u; // +90 deg / +135 deg alternating
                bestMatchedSlot->failCount = nextFails;
                ++bestMatchedSlot->failTotal;
                bestMatchedSlot->angleStep = (curAngleStep + rotDelta) % 8u;
                bestMatchedSlot->nextAllowedTick = now + ((nextFails >= 8u) ? 1800ULL : 200ULL);
                bestMatchedSlot->lastReason = callOk ? "navFail" : "tpExc";
            }
        }

        // Ultra-light RAM telemetry: strictly 1 single line every 10 seconds during Siege (0.0ms FPS cost!)
        if (wantTelDump)
        {
            s_lastTelLogTick = now;
            char telBuf[512]{};
            int pos = std::snprintf(telBuf, sizeof(telBuf), "Captain Forms: LeashTel(max=%dm rr=%zu mgr=%zu thr=%d ret=%d pt=%u sa=%u)", maxDistM, s_rrCursor, spawnCount, thronePaused ? 1 : 0, retreatingBossCount, g_ptCallCount.load(std::memory_order_relaxed), g_saCallCount.load(std::memory_order_relaxed));
            int printed = 0;
            for (std::size_t i = 0; i < s_cdSlots.size() && printed < 8 && pos > 0 && static_cast<std::size_t>(pos) + 64 < sizeof(telBuf); ++i)
            {
                const auto& s = s_cdSlots[i];
                if (!s.ent)
                    continue;
                const int n = std::snprintf(
                    telBuf + pos,
                    sizeof(telBuf) - static_cast<std::size_t>(pos),
                    " [%d:%.0fm ok=%u fn=%u %s]",
                    printed,
                    s.lastDistM,
                    s.okTotal,
                    s.failTotal,
                    s.lastReason ? s.lastReason : "?");
                if (n > 0)
                    pos += n;
                ++printed;
            }
            if (printed > 0)
                CF_LOG_VERBOSE("%s", telBuf);
        }
    }

    bool IsSiegeModeActive()
    {
        return g_cachedSiegeActive.load(std::memory_order_relaxed);
    }

    bool IsAnyVoiceMuted()
    {
        return g_anyBossVoiceMuted.load(std::memory_order_relaxed);
    }

    int GetMutedVoiceCount()
    {
        return g_mutedBossVoiceCount.load(std::memory_order_relaxed);
    }

    void RequestGarrisonTraitLockFix()
    {
        g_pendingGarrisonFix.store(true, std::memory_order_release);
        g_lastAction = "Garrison Trait-Lock Fix queued for next game frame...";
    }

    std::uint32_t GetVoiceMuteBlockedCount()
    {
        return g_voMuteBlockedCount.load(std::memory_order_relaxed);
    }

    void SyncVoiceMuteFlags()
    {
        const bool wasIdrilMuted = g_muteAllBossVoices.load(std::memory_order_relaxed) ||
            g_bossVoiceMuted[9].load(std::memory_order_relaxed);
        const bool wasCastamirMuted = g_muteAllBossVoices.load(std::memory_order_relaxed) ||
            g_bossVoiceMuted[10].load(std::memory_order_relaxed);
        const bool muteAll = Settings::muteAllBossVoices;
        bool anyMuted = muteAll;
        int indivMutedCount = 0;
        for (int i = 0; i < 11; ++i)
        {
            const bool m = Settings::muteBossVoice[i];
            g_bossVoiceMuted[i].store(m, std::memory_order_relaxed);
            if (m)
                ++indivMutedCount;
            anyMuted = anyMuted || m;
        }
        const bool nowIdrilMuted = muteAll || Settings::muteBossVoice[9];
        if (wasIdrilMuted && !nowIdrilMuted)
            g_idrilVoxResetPending.store(true, std::memory_order_release);
        const bool nowCastamirMuted = muteAll || Settings::muteBossVoice[10];
        if (wasCastamirMuted && !nowCastamirMuted)
            g_castamirVoxResetPending.store(true, std::memory_order_release);
        g_mutedBossVoiceCount.store(indivMutedCount, std::memory_order_relaxed);
        g_muteAllBossVoices.store(muteAll, std::memory_order_relaxed);
        g_anyBossVoiceMuted.store(anyMuted, std::memory_order_release);
        g_voMuteDbgLogs.store(0, std::memory_order_relaxed);
        g_voPassDbgLogs.store(0, std::memory_order_relaxed);
        g_vo790DbgLogs.store(0, std::memory_order_relaxed);
        g_voDlgBlkLogs.store(0, std::memory_order_relaxed);
        g_voDlgObsLogs.store(0, std::memory_order_relaxed);
    }

    void TickPeriodicProtections()
    {
        if (!g_running || !g_runtimeHooksReady.load(std::memory_order_acquire) || !g_tgRecords.witchKingReady)
            return;

        static std::atomic<ULONGLONG> s_lastCheckTick{ 0 };
        const ULONGLONG now = GetTickCount64();
        const ULONGLONG fortStart = g_fortAssaultStartTick.load(std::memory_order_relaxed);
        const bool fastMode = g_hasLiveTrackedBoss.load(std::memory_order_relaxed) ||
            (now < g_mapTransitionUntilTick.load(std::memory_order_relaxed)) ||
            (fortStart != 0 && (now - fortStart < 300000ULL) && g_fallbackSpawnedThisMap.load(std::memory_order_relaxed) < 6);
        const ULONGLONG minIntervalMs = fastMode ? 100ULL : 1000ULL;
        ULONGLONG prev = s_lastCheckTick.load(std::memory_order_relaxed);
        if (now - prev < minIntervalMs)
            return;
        if (!s_lastCheckTick.compare_exchange_strong(prev, now))
            return;

        g_autoTeleportTickDue.store(true, std::memory_order_release);
    }

    Address GetLiveCaptain()
    {
        if (!g_hookBlock)
            return 0;
        Address current = 0;
        Read(g_hookBlock + 0x100, current);
        return current;
    }

    Address GetTargetCaptain()
    {
        return g_targetCaptain.load();
    }

    const std::vector<std::pair<std::string, Address>>& GetClasses()
    {
        static std::vector<std::pair<std::string, Address>> result;
        result.clear();
        result.reserve(g_classes.size());
        for (const auto& item : g_classes)
            result.emplace_back(item.name, item.value);
        return result;
    }

    const std::vector<std::pair<std::string, Address>>& GetLookCatalog(LookSlot slot)
    {
        static std::vector<std::pair<std::string, Address>> result;
        const std::vector<CatalogItem>* source = nullptr;
        switch (slot)
        {
        case LookSlot::BaseModel: source = &g_models; break;
        case LookSlot::BodyModel:
        case LookSlot::HairModel: source = &g_modelPieces; break;
        case LookSlot::HeadModel: source = &g_modelHeads; break;
        case LookSlot::WeaponLeft: source = &g_items; break;
        case LookSlot::WeaponLeftAppearance: source = &g_weaponData; break;
        }
        result.clear();
        if (source)
        {
            result.reserve(source->size());
            for (const auto& item : *source)
                result.emplace_back(item.name, item.value);
        }
        return result;
    }

    const char* GetStatus()
    {
        return g_status.c_str();
    }

    void CaptureCurrentCaptain()
    {
        const Address target = GetLiveCaptain();
        g_targetCaptain = target;
        g_hasOriginalLook = false;
        if (!target)
        {
            g_lastAction = "No live captain pointer. Open a captain's Details screen first.";
            return;
        }

        g_lastAction = "Captain captured successfully.";
        Address modelData = 0;
        if (!Read(target + FmOffset::SMCStorage, modelData) || !modelData)
            return;
        const Address locations[6] = {
            modelData + 0x20, modelData + 0x28, modelData + 0x30,
            modelData + 0x38, target + 0x50 + 0x38, target + 0x50 + 0x40
        };
        for (std::size_t i = 0; i < g_originalLook.size(); ++i)
            if (!Read(locations[i], g_originalLook[i]))
                return;
        g_hasOriginalLook = true;
    }

    bool ApplyClass(Address classEntry)
    {
        const Address target = g_targetCaptain.load();
        if (!target || !IsReadable(target + FmOffset::CharacterRecord, sizeof(Address)) || !classEntry)
            return false;
        return WriteProtected(target + FmOffset::CharacterRecord, classEntry);
    }

    bool ApplyLook(LookSlot slot, Address entry)
    {
        const Address target = g_targetCaptain.load();
        if (!target || !entry)
            return false;

        Address destination = 0;
        switch (slot)
        {
        case LookSlot::BaseModel:
        case LookSlot::BodyModel:
        case LookSlot::HeadModel:
        case LookSlot::HairModel:
        {
            Address modelData = 0;
            if (!Read(target + FmOffset::SMCStorage, modelData) || !modelData)
                return false;
            const Address offset = slot == LookSlot::BaseModel ? 0x20 :
                slot == LookSlot::BodyModel ? 0x28 :
                slot == LookSlot::HeadModel ? 0x30 : 0x38;
            destination = modelData + offset;
            break;
        }
        case LookSlot::WeaponLeft:
            destination = target + 0x50 + 0x38;
            break;
        case LookSlot::WeaponLeftAppearance:
            destination = target + 0x50 + 0x40;
            break;
        }

        return destination ? WriteProtected(destination, entry) : false;
    }

    bool RestoreCapturedLook()
    {
        const Address target = g_targetCaptain.load();
        Address modelData = 0;
        if (!g_hasOriginalLook || !target || !Read(target + FmOffset::SMCStorage, modelData) || !modelData)
            return false;
        const Address locations[6] = {
            modelData + 0x20, modelData + 0x28, modelData + 0x30,
            modelData + 0x38, target + 0x50 + 0x38, target + 0x50 + 0x40
        };
        for (std::size_t i = 0; i < g_originalLook.size(); ++i)
        {
            if (!WriteProtected(locations[i], g_originalLook[i]))
                return false;
        }
        return true;
    }

    TargetSummary GetTargetSummary()
    {
        TargetSummary s;
        s.lastAction = g_lastAction;
        const Address fm = g_targetCaptain.load();
        if (!fm || !IsReadable(fm, 0x528))
            return s;

        s.valid = true;
        Address spawnedChar = 0, charRec = 0, rowRec = 0, roleRec = 0, tribeRec = 0;
        if (Read(fm + FmOffset::SpawnedChar, spawnedChar))
            s.spawned = (spawnedChar != 0);
        if (Read(fm + FmOffset::CharacterRecord, charRec))
            s.characterName = ReadRecordName(charRec);
        if (Read(fm + FmOffset::RoleRecord, roleRec))
            s.roleName = ReadRecordName(roleRec);
        if (Read(fm + FmOffset::TribeRecord, tribeRec))
            s.tribeName = ReadRecordName(tribeRec);
        if (Read(fm + FmOffset::FactionRow, rowRec))
        {
            s.rowName = ReadRecordName(rowRec);
            s.isOverlord = ContainsInsensitive(s.rowName, "overlord");
            s.isCaptainRow = ContainsInsensitive(s.rowName, "captain");
        }
        std::int32_t lvl = 0;
        if (Read(fm + FmOffset::MenaceLevel, lvl))
            s.level = lvl + 1;

        char nameBuf[33]{};
        if (IsReadable(fm + FmOffset::NameText, 32))
            std::memcpy(nameBuf, reinterpret_cast<const void*>(fm + FmOffset::NameText), 32);
        s.name = nameBuf;

        auto fnGetFlagBit = ResolveFn<bool(__fastcall*)(void*, std::uint32_t)>(Rva::GetFlagBit);
        auto fnGetBgSlot = ResolveFn<std::int32_t(__fastcall*)(void*)>(Rva::GetBodyguardSlot);
        if (fnGetBgSlot)
            s.bodyguardSlot = fnGetBgSlot(reinterpret_cast<void*>(fm));
        if (fnGetFlagBit)
        {
            s.alive = !fnGetFlagBit(reinterpret_cast<void*>(fm), 2);
            s.isFollower = fnGetFlagBit(reinterpret_cast<void*>(fm), 27);
            s.isBodyguard = fnGetFlagBit(reinterpret_cast<void*>(fm), 29) && (s.bodyguardSlot >= 0);
        }
        if (void* mgr = GetLiveBundleMgr())
        {
            if (g_tgRecords.bundleBalrog && g_origIsBundleLoaded)
                s.bundleLoaded = g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(g_tgRecords.bundleBalrog));
            if (g_tgRecords.bundleWitchKing && g_origIsBundleLoaded)
                s.witchKingBundleLoaded = g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(g_tgRecords.bundleWitchKing));
            if (g_tgRecords.bundleIsildur && g_origIsBundleLoaded)
                s.isildurBundleLoaded = g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(g_tgRecords.bundleIsildur));
            if (g_tgRecords.bundleSisters && g_origIsBundleLoaded)
                s.sistersBundleLoaded = g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(g_tgRecords.bundleSisters));
            if (g_tgRecords.bundleSuladan && g_origIsBundleLoaded)
                s.suladanBundleLoaded = g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(g_tgRecords.bundleSuladan));
            if (g_tgRecords.bundleHelm && g_origIsBundleLoaded)
                s.helmBundleLoaded = g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(g_tgRecords.bundleHelm));
            if (g_tgRecords.bundleSauronWar && g_origIsBundleLoaded)
                s.sauronWarBundleLoaded = g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(g_tgRecords.bundleSauronWar));
            if (g_tgRecords.bundleAnnatar && g_origIsBundleLoaded)
                s.annatarBundleLoaded = g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(g_tgRecords.bundleAnnatar));
            if (g_tgRecords.bundleBaranor && g_origIsBundleLoaded)
                s.baranorBundleLoaded = g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(g_tgRecords.bundleBaranor));
            if (g_tgRecords.bundleIdril && g_origIsBundleLoaded)
                s.idrilBundleLoaded = g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(g_tgRecords.bundleIdril));
            if (g_tgRecords.bundleCastamir && g_origIsBundleLoaded)
                s.castamirBundleLoaded = g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(g_tgRecords.bundleCastamir));
        }
        s.whipBundleLoaded = IsWhipDynamicLoaded();
        s.wkMaceBundleLoaded = IsWkMaceDynamicLoaded();
        s.isSwordBundleLoaded = IsIsSwordDynamicLoaded();
        s.sickleChainBundleLoaded = IsSickleChainDynamicLoaded();
        s.sulSwordBundleLoaded = IsSulSwordDynamicLoaded();
        s.helmHammerBundleLoaded = IsHelmHammerDynamicLoaded();
        s.sauronMaceBundleLoaded = IsSauronMaceDynamicLoaded();
        return s;
    }

    void GetBundleStatus(bool& balrogLoaded, bool& whipLoaded)
    {
        const BundleStatus bs = GetAllBundleStatus();
        balrogLoaded = bs.balrogLoaded;
        whipLoaded = bs.whipLoaded;
    }

    BundleStatus GetAllBundleStatus()
    {
        BundleStatus bs{};
        if (void* mgr = GetLiveBundleMgr())
        {
            if (g_tgRecords.bundleBalrog && g_origIsBundleLoaded)
                bs.balrogLoaded = g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(g_tgRecords.bundleBalrog));
            if (g_tgRecords.bundleWitchKing && g_origIsBundleLoaded)
                bs.witchKingLoaded = g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(g_tgRecords.bundleWitchKing));
            if (g_tgRecords.bundleIsildur && g_origIsBundleLoaded)
                bs.isildurLoaded = g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(g_tgRecords.bundleIsildur));
            if (g_tgRecords.bundleSisters && g_origIsBundleLoaded)
                bs.sistersLoaded = g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(g_tgRecords.bundleSisters));
            if (g_tgRecords.bundleSuladan && g_origIsBundleLoaded)
                bs.suladanLoaded = g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(g_tgRecords.bundleSuladan));
            if (g_tgRecords.bundleHelm && g_origIsBundleLoaded)
                bs.helmLoaded = g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(g_tgRecords.bundleHelm));
            if (g_tgRecords.bundleSauronWar && g_origIsBundleLoaded)
                bs.sauronWarLoaded = g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(g_tgRecords.bundleSauronWar));
            if (g_tgRecords.bundleAnnatar && g_origIsBundleLoaded)
                bs.annatarLoaded = g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(g_tgRecords.bundleAnnatar));
            if (g_tgRecords.bundleBaranor && g_origIsBundleLoaded)
                bs.baranorLoaded = g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(g_tgRecords.bundleBaranor));
            if (g_tgRecords.bundleIdril && g_origIsBundleLoaded)
                bs.idrilLoaded = g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(g_tgRecords.bundleIdril));
            if (g_tgRecords.bundleCastamir && g_origIsBundleLoaded)
                bs.castamirLoaded = g_origIsBundleLoaded(mgr, reinterpret_cast<void*>(g_tgRecords.bundleCastamir));
        }
        bs.whipLoaded = IsWhipDynamicLoaded();
        bs.wkMaceLoaded = IsWkMaceDynamicLoaded();
        bs.isSwordLoaded = IsIsSwordDynamicLoaded();
        bs.sickleChainLoaded = IsSickleChainDynamicLoaded();
        bs.sulSwordLoaded = IsSulSwordDynamicLoaded();
        bs.helmHammerLoaded = IsHelmHammerDynamicLoaded();
        bs.sauronMaceLoaded = IsSauronMaceDynamicLoaded();
        return bs;
    }

    bool IsTarGorothReady()
    {
        return g_tgRecords.tarGorothReady;
    }

    bool IsWitchKingReady()
    {
        return g_tgRecords.witchKingReady;
    }

    bool IsIsildurReady()
    {
        return g_tgRecords.isildurReady;
    }

    bool IsNazgulSistersReady()
    {
        return g_tgRecords.sistersReady;
    }

    bool IsSuladanReady()
    {
        return g_tgRecords.suladanReady;
    }

    bool IsHelmReady()
    {
        return g_tgRecords.helmReady;
    }

    bool IsSauronWarReady()
    {
        return g_tgRecords.sauronWarReady;
    }

    bool IsAnnatarReady()
    {
        return g_tgRecords.annatarReady;
    }

    bool IsBaranorReady()
    {
        return g_tgRecords.baranorReady;
    }

    bool IsIdrilReady()
    {
        return g_tgRecords.idrilReady;
    }

    bool IsCastamirReady()
    {
        return g_tgRecords.castamirReady;
    }

    bool IsBossPresetReady(BossPreset preset)
    {
        if (preset == BossPreset::Castamir)
            return g_tgRecords.castamirReady;
        if (preset == BossPreset::Baranor)
            return g_tgRecords.baranorReady;
        if (preset == BossPreset::Idril)
            return g_tgRecords.idrilReady;
        if (preset == BossPreset::Annatar)
            return g_tgRecords.annatarReady;
        if (preset == BossPreset::SauronWar)
            return g_tgRecords.sauronWarReady;
        if (preset == BossPreset::Hammerhand)
            return g_tgRecords.helmReady;
        if (preset == BossPreset::Suladan)
            return g_tgRecords.suladanReady;
        if (preset == BossPreset::NazgulSisters)
            return g_tgRecords.sistersReady;
        if (preset == BossPreset::Isildur)
            return g_tgRecords.isildurReady;
        return preset == BossPreset::WitchKing ? g_tgRecords.witchKingReady : g_tgRecords.tarGorothReady;
    }

    bool ConvertTargetToTarGoroth(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe)
    {
        if (!g_tgRecords.tarGorothReady)
        {
            g_lastAction = "Tar-Goroth records are not ready yet.";
            return false;
        }

        const Address fm = g_targetCaptain.load();
        bool isCaptainRow = false;
        if (!ValidateTargetForMutation(fm, allowOverlordUnsafe, g_lastAction, isCaptainRow))
            return false;

        std::vector<Address> pickers;
        pickers.push_back(g_tgRecords.pickerLegendary);
        for (Address p : g_tgRecords.immunityPickers)
            pickers.push_back(p);

        const bool ok = ApplyFullBossRecipe(
            fm,
            g_tgRecords.charBalrog,
            g_tgRecords.treeBalrog,
            g_tgRecords.persSilent,
            g_tgRecords.roleEmpty,
            g_tgRecords.tribeSauron,
            g_tgRecords.rarityLegendary,
            kHashAppNameTarGoroth,
            pickers,
            makeFollower,
            makeBodyguard,
            isCaptainRow);

        if (!ok)
        {
            g_lastAction = "Failed to apply Tar-Goroth preset to FactionMember.";
            return false;
        }

        SaveTargetAsTemplate();
        auto fnGetBgSlot = ResolveFn<std::int32_t(__fastcall*)(void*)>(Rva::GetBodyguardSlot);
        const std::int32_t finalBgSlot = fnGetBgSlot ? fnGetBgSlot(reinterpret_cast<void*>(fm)) : -1;
        if (makeBodyguard && isCaptainRow && finalBgSlot < 0)
        {
            g_lastAction = "Tar-Goroth applied! WARNING: Bodyguard not assigned (slot=-1). Check log or try a captain without an active mission!";
        }
        else if (makeBodyguard && finalBgSlot >= 0)
        {
            g_lastAction = "Tar-Goroth applied + Bodyguard OK (slot " + std::to_string(finalBgSlot) + ")!";
        }
        else
        {
            g_lastAction = "Tar-Goroth applied! (Model, AI_Balrog, Silent Voice, 8 Immunities, Legendary).";
        }
        CF_LOG_VERBOSE("Captain Forms: %s (fm=0x%llx)", g_lastAction.c_str(), static_cast<unsigned long long>(fm));
        return true;
    }

    bool ConvertTargetToWitchKing(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe)
    {
        if (!g_tgRecords.witchKingReady)
        {
            g_lastAction = "Witch-king records are not ready yet.";
            return false;
        }

        const Address fm = g_targetCaptain.load();
        bool isCaptainRow = false;
        if (!ValidateTargetForMutation(fm, allowOverlordUnsafe, g_lastAction, isCaptainRow))
            return false;

        std::vector<Address> pickers;
        pickers.push_back(g_tgRecords.pickerLegendary);
        for (Address p : g_tgRecords.immunityPickers)
            pickers.push_back(p);

        const bool ok = ApplyFullBossRecipe(
            fm,
            g_tgRecords.charWitchKing,
            g_tgRecords.treeWitchKing,
            g_tgRecords.persWitchKing,
            g_tgRecords.roleEmpty,
            g_tgRecords.tribeMystic,
            g_tgRecords.rarityLegendary,
            kHashAppNameWitchKing,
            pickers,
            makeFollower,
            makeBodyguard,
            isCaptainRow);

        if (!ok)
        {
            g_lastAction = "Failed to apply Witch-king preset to FactionMember.";
            return false;
        }

        SaveTargetAsTemplate();
        auto fnGetBgSlot = ResolveFn<std::int32_t(__fastcall*)(void*)>(Rva::GetBodyguardSlot);
        const std::int32_t finalBgSlot = fnGetBgSlot ? fnGetBgSlot(reinterpret_cast<void*>(fm)) : -1;
        if (makeBodyguard && isCaptainRow && finalBgSlot < 0)
        {
            g_lastAction = "Witch-king applied! WARNING: Bodyguard not assigned (slot=-1). Check log or try a captain without an active mission!";
        }
        else if (makeBodyguard && finalBgSlot >= 0)
        {
            g_lastAction = "Witch-king applied + Bodyguard OK (slot " + std::to_string(finalBgSlot) + ")!";
        }
        else
        {
            g_lastAction = "The Witch-king of Angmar applied! (Silent Voice, Nazgul Tribe, 8 Immunities, Legendary).";
        }
        CF_LOG_VERBOSE("Captain Forms: %s (fm=0x%llx)", g_lastAction.c_str(), static_cast<unsigned long long>(fm));
        return true;
    }

    bool ConvertTargetToIsildur(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe)
    {
        if (!g_tgRecords.isildurReady)
        {
            g_lastAction = "Isildur records are not ready yet.";
            return false;
        }

        const Address fm = g_targetCaptain.load();
        bool isCaptainRow = false;
        if (!ValidateTargetForMutation(fm, allowOverlordUnsafe, g_lastAction, isCaptainRow))
            return false;

        std::vector<Address> pickers;
        pickers.push_back(g_tgRecords.pickerLegendary);
        for (Address p : g_tgRecords.immunityPickers)
            pickers.push_back(p);

        const bool ok = ApplyFullBossRecipe(
            fm,
            g_tgRecords.charIsildur,
            g_tgRecords.treeIsildur,
            g_tgRecords.persIsildur,
            g_tgRecords.roleEmpty,
            g_tgRecords.tribeMystic,
            g_tgRecords.rarityLegendary,
            kHashAppNameIsildur,
            pickers,
            makeFollower,
            makeBodyguard,
            isCaptainRow);

        if (!ok)
        {
            g_lastAction = "Failed to apply Isildur preset to FactionMember.";
            return false;
        }

        SaveTargetAsTemplate();
        auto fnGetBgSlot = ResolveFn<std::int32_t(__fastcall*)(void*)>(Rva::GetBodyguardSlot);
        const std::int32_t finalBgSlot = fnGetBgSlot ? fnGetBgSlot(reinterpret_cast<void*>(fm)) : -1;
        if (makeBodyguard && isCaptainRow && finalBgSlot < 0)
        {
            g_lastAction = "Isildur applied! WARNING: Bodyguard not assigned (slot=-1). Check log or try a captain without an active mission!";
        }
        else if (makeBodyguard && finalBgSlot >= 0)
        {
            g_lastAction = "Isildur (Permanent Warform) applied + Bodyguard OK (slot " + std::to_string(finalBgSlot) + ")!";
        }
        else
        {
            g_lastAction = "Isildur (Nazgul - Permanent Warform) applied! (Silent Voice, Nazgul Tribe, 8 Immunities, Legendary).";
        }
        CF_LOG_VERBOSE("Captain Forms: %s (fm=0x%llx)", g_lastAction.c_str(), static_cast<unsigned long long>(fm));
        return true;
    }

    bool ConvertTargetToNazgulSisters(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe)
    {
        if (!g_tgRecords.sistersReady)
        {
            g_lastAction = "Nazgul Sisters records are not ready yet.";
            return false;
        }

        const Address fm = g_targetCaptain.load();
        bool isCaptainRow = false;
        if (!ValidateTargetForMutation(fm, allowOverlordUnsafe, g_lastAction, isCaptainRow))
            return false;

        std::vector<Address> pickers;
        pickers.push_back(g_tgRecords.pickerLegendary);
        if (g_tgRecords.pickerTwinMount)
            pickers.push_back(g_tgRecords.pickerTwinMount);
        for (Address p : g_tgRecords.immunityPickers)
            pickers.push_back(p);

        const bool ok = ApplyFullBossRecipe(
            fm,
            g_tgRecords.charTwin1,
            g_tgRecords.treeSisters,
            g_tgRecords.persSisters,
            g_tgRecords.roleSisters,
            g_tgRecords.tribeMystic,
            g_tgRecords.rarityLegendary,
            kHashAppNameNazgulSisters,
            pickers,
            makeFollower,
            makeBodyguard,
            isCaptainRow);

        if (!ok)
        {
            g_lastAction = "Failed to apply Nazgul Sisters preset to FactionMember.";
            return false;
        }

        // Verify resolved trait slots (confirms Trait_DLC3_Nazgul_2_Mount actually bound on FM)
        std::string traitDiag;
        {
            Address begin = 0, end = 0;
            if (Read(fm + FmOffset::TraitSlotsBegin, begin) && Read(fm + FmOffset::TraitSlotsEnd, end) && begin && end > begin)
            {
                const std::size_t count = (end - begin) / sizeof(TraitSlot);
                for (std::size_t idx = 0; idx < count && idx < 32; ++idx)
                {
                    TraitSlot slot{};
                    if (!Read(begin + idx * sizeof(TraitSlot), slot))
                        continue;
                    if (!traitDiag.empty())
                        traitDiag += ",";
                    if (slot.resolvedTrait)
                        traitDiag += ReadRecordName(slot.resolvedTrait);
                    else if (slot.picker)
                        traitDiag += std::string("UNRES:") + ReadRecordName(slot.picker);
                }
            }
        }

        SaveTargetAsTemplate();
        auto fnGetBgSlot = ResolveFn<std::int32_t(__fastcall*)(void*)>(Rva::GetBodyguardSlot);
        const std::int32_t finalBgSlot = fnGetBgSlot ? fnGetBgSlot(reinterpret_cast<void*>(fm)) : -1;
        if (makeBodyguard && isCaptainRow && finalBgSlot < 0)
        {
            g_lastAction = "Nazgul Sisters applied! WARNING: Bodyguard not assigned (slot=-1). Check log or try a captain without an active mission!";
        }
        else if (makeBodyguard && finalBgSlot >= 0)
        {
            g_lastAction = "Nazgul Sisters (2-in-1 Twin Bosses) applied + Bodyguard OK (slot " + std::to_string(finalBgSlot) + ")!";
        }
        else
        {
            g_lastAction = "Nazgul Sisters (2-in-1 Twin Bosses) applied! (DLC3_NazgulTwins + Twin_2 Mount, Kusarigama, Hover 5-proj, 8 Immunities).";
        }
        CF_LOG_VERBOSE(
            "Captain Forms: %s (fm=0x%llx role=0x%llx mountPicker=0x%llx traits=[%s])",
            g_lastAction.c_str(),
            static_cast<unsigned long long>(fm),
            static_cast<unsigned long long>(g_tgRecords.roleSisters),
            static_cast<unsigned long long>(g_tgRecords.pickerTwinMount),
            traitDiag.c_str());
        return true;
    }

    bool ConvertTargetToSuladan(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe)
    {
        if (!g_tgRecords.suladanReady)
        {
            g_lastAction = "Suladan records are not ready yet.";
            return false;
        }

        const Address fm = g_targetCaptain.load();
        bool isCaptainRow = false;
        if (!ValidateTargetForMutation(fm, allowOverlordUnsafe, g_lastAction, isCaptainRow))
            return false;

        std::vector<Address> pickers;
        pickers.push_back(g_tgRecords.pickerLegendary);
        for (Address p : g_tgRecords.immunityPickers)
            pickers.push_back(p);

        const bool ok = ApplyFullBossRecipe(
            fm,
            g_tgRecords.charSuladan,
            g_tgRecords.treeSuladan,
            g_tgRecords.persSuladan,
            g_tgRecords.roleEmpty,
            g_tgRecords.tribeMystic,
            g_tgRecords.rarityLegendary,
            kHashAppNameSuladan,
            pickers,
            makeFollower,
            makeBodyguard,
            isCaptainRow);

        if (!ok)
        {
            g_lastAction = "Failed to apply Suladan preset to FactionMember.";
            return false;
        }

        SaveTargetAsTemplate();
        auto fnGetBgSlot = ResolveFn<std::int32_t(__fastcall*)(void*)>(Rva::GetBodyguardSlot);
        const std::int32_t finalBgSlot = fnGetBgSlot ? fnGetBgSlot(reinterpret_cast<void*>(fm)) : -1;
        if (makeBodyguard && isCaptainRow && finalBgSlot < 0)
        {
            g_lastAction = "Suladan applied! WARNING: Bodyguard not assigned (slot=-1). Check log or try a captain without an active mission!";
        }
        else if (makeBodyguard && finalBgSlot >= 0)
        {
            g_lastAction = "Suladan (Head-Exploder Curse Dome) applied + Bodyguard OK (slot " + std::to_string(finalBgSlot) + ")!";
        }
        else
        {
            g_lastAction = "Suladan (Nazgul - Head-Exploder Curse Dome) applied! (Silent Voice, Nazgul Tribe, 8 Immunities, Legendary).";
        }
        CF_LOG_VERBOSE("Captain Forms: %s (fm=0x%llx)", g_lastAction.c_str(), static_cast<unsigned long long>(fm));
        return true;
    }

    bool ConvertTargetToHelm(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe)
    {
        if (!g_tgRecords.helmReady)
        {
            g_lastAction = "Helm Hammerhand records are not ready yet.";
            return false;
        }

        const Address fm = g_targetCaptain.load();
        bool isCaptainRow = false;
        if (!ValidateTargetForMutation(fm, allowOverlordUnsafe, g_lastAction, isCaptainRow))
            return false;

        std::vector<Address> pickers;
        pickers.push_back(g_tgRecords.pickerLegendary);
        for (Address p : g_tgRecords.immunityPickers)
            pickers.push_back(p);

        const bool ok = ApplyFullBossRecipe(
            fm,
            g_tgRecords.charHelm,
            g_tgRecords.treeHelm,
            g_tgRecords.persHelm,
            g_tgRecords.roleEmpty,
            g_tgRecords.tribeMystic,
            g_tgRecords.rarityLegendary,
            kHashAppNameHammerhand,
            pickers,
            makeFollower,
            makeBodyguard,
            isCaptainRow);

        if (!ok)
        {
            g_lastAction = "Failed to apply Helm Hammerhand preset to FactionMember.";
            return false;
        }

        SaveTargetAsTemplate();
        auto fnGetBgSlot = ResolveFn<std::int32_t(__fastcall*)(void*)>(Rva::GetBodyguardSlot);
        const std::int32_t finalBgSlot = fnGetBgSlot ? fnGetBgSlot(reinterpret_cast<void*>(fm)) : -1;
        if (makeBodyguard && isCaptainRow && finalBgSlot < 0)
        {
            g_lastAction = "Helm Hammerhand applied! WARNING: Bodyguard not assigned (slot=-1). Check log or try a captain without an active mission!";
        }
        else if (makeBodyguard && finalBgSlot >= 0)
        {
            g_lastAction = "Helm Hammerhand (Drake & Hammer) applied + Bodyguard OK (slot " + std::to_string(finalBgSlot) + ")!";
        }
        else
        {
            g_lastAction = "Helm Hammerhand (Nazgul - Drake & Hammer) applied! (Silent Voice, Nazgul Tribe, 8 Immunities, Legendary).";
        }
        CF_LOG_VERBOSE("Captain Forms: %s (fm=0x%llx)", g_lastAction.c_str(), static_cast<unsigned long long>(fm));
        return true;
    }

    bool ConvertTargetToSauronWar(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe)
    {
        if (!g_tgRecords.sauronWarReady)
        {
            g_lastAction = "Sauron (War Form) records are not ready yet.";
            return false;
        }

        const Address fm = g_targetCaptain.load();
        bool isCaptainRow = false;
        if (!ValidateTargetForMutation(fm, allowOverlordUnsafe, g_lastAction, isCaptainRow))
            return false;

        std::vector<Address> pickers;
        pickers.push_back(g_tgRecords.pickerLegendary);
        for (Address p : g_tgRecords.immunityPickers)
            pickers.push_back(p);

        const bool ok = ApplyFullBossRecipe(
            fm,
            g_tgRecords.charSauronWar,
            g_tgRecords.treeSauronWar,
            g_tgRecords.persSauronWar,
            g_tgRecords.roleSauronWar ? g_tgRecords.roleSauronWar : g_tgRecords.roleEmpty,
            g_tgRecords.tribeSauron,
            g_tgRecords.rarityLegendary,
            kHashAppNameSauron,
            pickers,
            makeFollower,
            makeBodyguard,
            isCaptainRow);

        if (!ok)
        {
            g_lastAction = "Failed to apply Sauron (War Form) preset to FactionMember.";
            return false;
        }

        SaveTargetAsTemplate();
        auto fnGetBgSlot = ResolveFn<std::int32_t(__fastcall*)(void*)>(Rva::GetBodyguardSlot);
        const std::int32_t finalBgSlot = fnGetBgSlot ? fnGetBgSlot(reinterpret_cast<void*>(fm)) : -1;
        if (makeBodyguard && isCaptainRow && finalBgSlot < 0)
        {
            g_lastAction = "Sauron (War Form) applied! WARNING: Bodyguard not assigned (slot=-1). Check log or try a captain without an active mission!";
        }
        else if (makeBodyguard && finalBgSlot >= 0)
        {
            g_lastAction = "Sauron (War Form) applied + Bodyguard OK (slot " + std::to_string(finalBgSlot) + ")!";
        }
        else
        {
            g_lastAction = "Sauron (War Form) applied! (Mace Boss, Sauron Tribe, Silent Voice, 8 Immunities, Legendary).";
        }
        CF_LOG_VERBOSE(
            "Captain Forms: [SAURON-WF] %s (fm=0x%llx char=0x%llx tree=0x%llx maceRAM=%d bgSlot=%d)",
            g_lastAction.c_str(),
            static_cast<unsigned long long>(fm),
            static_cast<unsigned long long>(g_tgRecords.charSauronWar),
            static_cast<unsigned long long>(g_tgRecords.treeSauronWar),
            IsSauronMaceDynamicLoaded() ? 1 : 0,
            static_cast<int>(finalBgSlot));
        return true;
    }

    bool ConvertTargetToAnnatar(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe)
    {
        if (!g_tgRecords.annatarReady)
        {
            g_lastAction = "Annatar (Fair Form) records are not ready yet.";
            return false;
        }

        const Address fm = g_targetCaptain.load();
        bool isCaptainRow = false;
        if (!ValidateTargetForMutation(fm, allowOverlordUnsafe, g_lastAction, isCaptainRow))
            return false;

        std::vector<Address> pickers;
        pickers.push_back(g_tgRecords.pickerLegendary);
        for (Address p : g_tgRecords.immunityPickers)
            pickers.push_back(p);

        const bool ok = ApplyFullBossRecipe(
            fm,
            g_tgRecords.charAnnatar,
            g_tgRecords.treeAnnatar,
            g_tgRecords.persAnnatar,
            g_tgRecords.roleAnnatar ? g_tgRecords.roleAnnatar : g_tgRecords.roleEmpty,
            g_tgRecords.tribeSauron,
            g_tgRecords.rarityLegendary,
            kHashAppNameAnnatar,
            pickers,
            makeFollower,
            makeBodyguard,
            isCaptainRow);

        if (!ok)
        {
            g_lastAction = "Failed to apply Annatar (Fair Form) preset to FactionMember.";
            return false;
        }

        // Garantir espada elfica [0x6E4003D5] e cabelo [0x6E400750] explicitamente
        InspectAndEnsureBossInventory(fm, "ConvertAnnatar", true);

        SaveTargetAsTemplate();
        auto fnGetBgSlot = ResolveFn<std::int32_t(__fastcall*)(void*)>(Rva::GetBodyguardSlot);
        const std::int32_t finalBgSlot = fnGetBgSlot ? fnGetBgSlot(reinterpret_cast<void*>(fm)) : -1;
        if (makeBodyguard && isCaptainRow && finalBgSlot < 0)
        {
            g_lastAction = "Annatar (Fair Form) applied! WARNING: Bodyguard not assigned (slot=-1). Check log or try a captain without an active mission!";
        }
        else if (makeBodyguard && finalBgSlot >= 0)
        {
            g_lastAction = "Annatar (Fair Form) applied + Bodyguard OK (slot " + std::to_string(finalBgSlot) + ")!";
        }
        else
        {
            g_lastAction = "Annatar (Fair Form) applied! (Elven Sword + Magic, Sauron Tribe, Silent Voice, 8 Immunities, Legendary).";
        }
        bool hasSw = false, hasHr = false;
        GetAnnatarEquippedFlags(fm, hasSw, hasHr);
        CF_LOG_VERBOSE(
            "Captain Forms: [ANNATAR] %s (fm=0x%llx char=0x%llx tree=0x%llx role=0x%llx hasSword=%d hasHair=%d bgSlot=%d)",
            g_lastAction.c_str(),
            static_cast<unsigned long long>(fm),
            static_cast<unsigned long long>(g_tgRecords.charAnnatar),
            static_cast<unsigned long long>(g_tgRecords.treeAnnatar),
            static_cast<unsigned long long>(g_tgRecords.roleAnnatar),
            hasSw ? 1 : 0,
            hasHr ? 1 : 0,
            static_cast<int>(finalBgSlot));
        return true;
    }

    bool ConvertTargetToBaranor(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe)
    {
        if (!g_tgRecords.baranorReady)
        {
            g_lastAction = "Baranor records are not ready yet.";
            return false;
        }

        const Address fm = g_targetCaptain.load();
        bool isCaptainRow = false;
        if (!ValidateTargetForMutation(fm, allowOverlordUnsafe, g_lastAction, isCaptainRow))
            return false;

        std::vector<Address> pickers;
        pickers.push_back(g_tgRecords.pickerLegendary);
        for (Address p : g_tgRecords.immunityPickers)
            pickers.push_back(p);

        const bool ok = ApplyFullBossRecipe(
            fm,
            g_tgRecords.charBaranor,
            g_tgRecords.treeBaranor,
            g_tgRecords.persBaranor,
            g_tgRecords.roleBaranor ? g_tgRecords.roleBaranor : g_tgRecords.roleEmpty,
            g_tgRecords.tribeGondor ? g_tgRecords.tribeGondor : g_tgRecords.tribeSauron,
            g_tgRecords.rarityLegendary,
            kHashAppNameBaranor,
            pickers,
            makeFollower,
            makeBodyguard,
            isCaptainRow);

        if (!ok)
        {
            g_lastAction = "Failed to apply Baranor preset to FactionMember.";
            return false;
        }

        InspectAndEnsureBossInventory(fm, "ConvertBaranor", true);

        SaveTargetAsTemplate();
        auto fnGetBgSlot = ResolveFn<std::int32_t(__fastcall*)(void*)>(Rva::GetBodyguardSlot);
        const std::int32_t finalBgSlot = fnGetBgSlot ? fnGetBgSlot(reinterpret_cast<void*>(fm)) : -1;
        if (makeBodyguard && isCaptainRow && finalBgSlot < 0)
            g_lastAction = "Baranor applied! WARNING: Bodyguard not assigned (slot=-1). Check log or try a captain without an active mission!";
        else if (makeBodyguard && finalBgSlot >= 0)
            g_lastAction = "Baranor applied + Bodyguard OK (slot " + std::to_string(finalBgSlot) + ")!";
        else
            g_lastAction = "Baranor applied! (Stage 2: 70k HP, Gondor Tribe, ~8k Dmg, High Block, Frequent Instakill & Balefire).";

        CF_LOG_VERBOSE(
            "Captain Forms: [BARANOR] %s (fm=0x%llx char=0x%llx tree=0x%llx role=0x%llx nameHash=0x%x bgSlot=%d)",
            g_lastAction.c_str(),
            static_cast<unsigned long long>(fm),
            static_cast<unsigned long long>(g_tgRecords.charBaranor),
            static_cast<unsigned long long>(g_tgRecords.treeBaranor),
            static_cast<unsigned long long>(g_tgRecords.roleBaranor),
            kHashAppNameBaranor,
            static_cast<int>(finalBgSlot));
        return true;
    }

    bool ConvertTargetToIdril(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe)
    {
        if (!g_tgRecords.idrilReady)
        {
            g_lastAction = "Idril records are not ready yet.";
            return false;
        }

        const Address fm = g_targetCaptain.load();
        bool isCaptainRow = false;
        if (!ValidateTargetForMutation(fm, allowOverlordUnsafe, g_lastAction, isCaptainRow))
            return false;

        std::vector<Address> pickers;
        pickers.push_back(g_tgRecords.pickerLegendary);
        for (Address p : g_tgRecords.immunityPickers)
            pickers.push_back(p);

        const bool ok = ApplyFullBossRecipe(
            fm,
            g_tgRecords.charIdril,
            g_tgRecords.treeIdril,
            g_tgRecords.persIdril,
            g_tgRecords.roleIdril ? g_tgRecords.roleIdril : g_tgRecords.roleEmpty,
            g_tgRecords.tribeGondor ? g_tgRecords.tribeGondor : g_tgRecords.tribeSauron,
            g_tgRecords.rarityLegendary,
            kHashAppNameIdril,
            pickers,
            makeFollower,
            makeBodyguard,
            isCaptainRow);

        if (!ok)
        {
            g_lastAction = "Failed to apply Idril preset to FactionMember.";
            return false;
        }

        InspectAndEnsureBossInventory(fm, "ConvertIdril", true);

        SaveTargetAsTemplate();
        auto fnGetBgSlot = ResolveFn<std::int32_t(__fastcall*)(void*)>(Rva::GetBodyguardSlot);
        const std::int32_t finalBgSlot = fnGetBgSlot ? fnGetBgSlot(reinterpret_cast<void*>(fm)) : -1;
        if (makeBodyguard && isCaptainRow && finalBgSlot < 0)
            g_lastAction = "Idril applied! WARNING: Bodyguard not assigned (slot=-1). Check log or try a captain without an active mission!";
        else if (makeBodyguard && finalBgSlot >= 0)
            g_lastAction = "Idril applied + Bodyguard OK (slot " + std::to_string(finalBgSlot) + ")!";
        else
            g_lastAction = "Idril applied! (90k HP, Gondor Tribe, Super Armor, 16 agile AI_Idril moves, Executions & PT-BR VO).";

        Address idPrevRole = 0, idMock = 0;
        Read(fm + FmOffset::PrevRoleRecord, idPrevRole);
        Read(fm + FmOffset::MockMember, idMock);
        CF_LOG_VERBOSE(
            "Captain Forms: [IDRIL] %s (fm=0x%llx char=0x%llx tree=0x%llx role=0x%llx prevRole=0x%llx mock=0x%llx nameHash=0x%x bgSlot=%d)",
            g_lastAction.c_str(),
            static_cast<unsigned long long>(fm),
            static_cast<unsigned long long>(g_tgRecords.charIdril),
            static_cast<unsigned long long>(g_tgRecords.treeIdril),
            static_cast<unsigned long long>(g_tgRecords.roleIdril),
            static_cast<unsigned long long>(idPrevRole),
            static_cast<unsigned long long>(idMock),
            kHashAppNameIdril,
            static_cast<int>(finalBgSlot));
        return true;
    }

    bool ConvertTargetToCastamir(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe)
    {
        if (!g_tgRecords.castamirReady)
        {
            g_lastAction = "General Castamir records are not ready yet.";
            return false;
        }

        const Address fm = g_targetCaptain.load();
        bool isCaptainRow = false;
        if (!ValidateTargetForMutation(fm, allowOverlordUnsafe, g_lastAction, isCaptainRow))
            return false;

        std::vector<Address> pickers;
        pickers.push_back(g_tgRecords.pickerLegendary);
        for (Address p : g_tgRecords.immunityPickers)
            pickers.push_back(p);

        const bool ok = ApplyFullBossRecipe(
            fm,
            g_tgRecords.charCastamir,
            g_tgRecords.treeCastamir,
            g_tgRecords.persCastamir,
            g_tgRecords.roleCastamir ? g_tgRecords.roleCastamir : g_tgRecords.roleEmpty,
            g_tgRecords.tribeGondor ? g_tgRecords.tribeGondor : g_tgRecords.tribeSauron,
            g_tgRecords.rarityLegendary,
            kHashAppNameCastamir,
            pickers,
            makeFollower,
            makeBodyguard,
            isCaptainRow);

        if (!ok)
        {
            g_lastAction = "Failed to apply General Castamir preset to FactionMember.";
            return false;
        }

        InspectAndEnsureBossInventory(fm, "ConvertCastamir", true);

        SaveTargetAsTemplate();
        auto fnGetBgSlot = ResolveFn<std::int32_t(__fastcall*)(void*)>(Rva::GetBodyguardSlot);
        const std::int32_t finalBgSlot = fnGetBgSlot ? fnGetBgSlot(reinterpret_cast<void*>(fm)) : -1;
        if (makeBodyguard && isCaptainRow && finalBgSlot < 0)
            g_lastAction = "General Castamir applied! WARNING: Bodyguard not assigned (slot=-1).";
        else if (makeBodyguard && finalBgSlot >= 0)
            g_lastAction = "General Castamir applied + Bodyguard OK (slot " + std::to_string(finalBgSlot) + ")!";
        else
            g_lastAction = "General Castamir applied! (135k HP, Gondor Tribe, Super Armor, CaptainSword, Executions & 7/7 PT-BR VO).";

        Address casPrevRole = 0, casMock = 0;
        Read(fm + FmOffset::PrevRoleRecord, casPrevRole);
        Read(fm + FmOffset::MockMember, casMock);
        CF_LOG_VERBOSE(
            "Captain Forms: [CASTAMIR] %s (fm=0x%llx char=0x%llx tree=0x%llx role=0x%llx prevRole=0x%llx mock=0x%llx nameHash=0x%x bgSlot=%d)",
            g_lastAction.c_str(),
            static_cast<unsigned long long>(fm),
            static_cast<unsigned long long>(g_tgRecords.charCastamir),
            static_cast<unsigned long long>(g_tgRecords.treeCastamir),
            static_cast<unsigned long long>(g_tgRecords.roleCastamir),
            static_cast<unsigned long long>(casPrevRole),
            static_cast<unsigned long long>(casMock),
            kHashAppNameCastamir,
            static_cast<int>(finalBgSlot));
        return true;
    }

    bool ConvertTargetToSelectedBoss(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe)
    {
        if (g_selectedBossPreset == static_cast<int>(BossPreset::Castamir))
            return ConvertTargetToCastamir(makeFollower, makeBodyguard, allowOverlordUnsafe);
        if (g_selectedBossPreset == static_cast<int>(BossPreset::Idril))
            return ConvertTargetToIdril(makeFollower, makeBodyguard, allowOverlordUnsafe);
        if (g_selectedBossPreset == static_cast<int>(BossPreset::Baranor))
            return ConvertTargetToBaranor(makeFollower, makeBodyguard, allowOverlordUnsafe);
        if (g_selectedBossPreset == static_cast<int>(BossPreset::Annatar))
            return ConvertTargetToAnnatar(makeFollower, makeBodyguard, allowOverlordUnsafe);
        if (g_selectedBossPreset == static_cast<int>(BossPreset::SauronWar))
            return ConvertTargetToSauronWar(makeFollower, makeBodyguard, allowOverlordUnsafe);
        if (g_selectedBossPreset == static_cast<int>(BossPreset::Hammerhand))
            return ConvertTargetToHelm(makeFollower, makeBodyguard, allowOverlordUnsafe);
        if (g_selectedBossPreset == static_cast<int>(BossPreset::Suladan))
            return ConvertTargetToSuladan(makeFollower, makeBodyguard, allowOverlordUnsafe);
        if (g_selectedBossPreset == static_cast<int>(BossPreset::NazgulSisters))
            return ConvertTargetToNazgulSisters(makeFollower, makeBodyguard, allowOverlordUnsafe);
        if (g_selectedBossPreset == static_cast<int>(BossPreset::Isildur))
            return ConvertTargetToIsildur(makeFollower, makeBodyguard, allowOverlordUnsafe);
        return (g_selectedBossPreset == static_cast<int>(BossPreset::WitchKing))
            ? ConvertTargetToWitchKing(makeFollower, makeBodyguard, allowOverlordUnsafe)
            : ConvertTargetToTarGoroth(makeFollower, makeBodyguard, allowOverlordUnsafe);
    }

    bool SetCaptainLevel(int newLevel)
    {
        const Address fm = g_targetCaptain.load();
        if (!fm || !IsReadable(fm, 0x528))
        {
            g_lastAction = "Capture a valid captain before changing level.";
            return false;
        }

        auto fnSetLevel = ResolveFn<void(__fastcall*)(void*, std::uint32_t)>(Rva::SetMenaceLevel);
        if (!fnSetLevel)
        {
            g_lastAction = "SetMenaceLevel function unavailable.";
            return false;
        }

        const int clamped = std::clamp(newLevel, 1, 85);
        std::int32_t beforeRaw = 0;
        Read(fm + FmOffset::MenaceLevel, beforeRaw);

        // If bit 41 (level increase lock) was set, clear it temporarily or verify after call
        auto fnGetFlagBit = ResolveFn<bool(__fastcall*)(void*, std::uint32_t)>(Rva::GetFlagBit);
        auto fnSetFlagBit = ResolveFn<void(__fastcall*)(void*, std::uint32_t, bool)>(Rva::SetFlagBit);
        const bool hadLockBit41 = (fnGetFlagBit && fnGetFlagBit(reinterpret_cast<void*>(fm), 41));
        if (hadLockBit41 && fnSetFlagBit)
            fnSetFlagBit(reinterpret_cast<void*>(fm), 41, false);

        fnSetLevel(reinterpret_cast<void*>(fm), static_cast<std::uint32_t>(clamped - 1));
        RefreshArmyUI(fm);

        std::int32_t afterRaw = 0;
        Read(fm + FmOffset::MenaceLevel, afterRaw);
        const int afterLvl = afterRaw + 1;
        g_lastAction = (afterLvl == clamped)
            ? ("Level changed to Lv " + std::to_string(afterLvl) + "!")
            : ("Level adjusted to Lv " + std::to_string(afterLvl) + " (requested Lv " + std::to_string(clamped) + "; allies cap at Talion's level).");

        CF_LOG_VERBOSE(
            "Captain Forms: SetCaptainLevel fm=0x%llx (%d -> %d, solicitado=%d, bit41=%d)",
            static_cast<unsigned long long>(fm),
            beforeRaw + 1,
            afterLvl,
            clamped,
            hadLockBit41 ? 1 : 0);
        return afterLvl > 1 || clamped == 1;
    }

    bool SaveTargetAsTemplate()
    {
        const Address fm = g_targetCaptain.load();
        if (!fm || !IsReadable(fm, 0x528))
        {
            g_lastAction = "Capture a valid captain before saving as a template.";
            return false;
        }

        CaptainTemplate tpl;
        tpl.sourceFactionMember = fm;
        if (!Read(fm + FmOffset::CharacterRecord, tpl.characterRecord) || !tpl.characterRecord)
            return false;
        Read(fm + FmOffset::CombatTreeRecord, tpl.combatTreeRecord);
        Read(fm + FmOffset::PersonalityRecord, tpl.personalityRecord);
        Read(fm + FmOffset::RoleRecord, tpl.roleRecord);
        Read(fm + FmOffset::TribeRecord, tpl.tribeRecord);
        Read(fm + FmOffset::RarityRecord, tpl.rarityRecord);
        Read(fm + FmOffset::NameStringHash, tpl.nameStringIdHash);

        char nameBuf[33]{};
        if (IsReadable(fm + FmOffset::NameText, 32))
            std::memcpy(nameBuf, reinterpret_cast<const void*>(fm + FmOffset::NameText), 32);
        tpl.displayName = nameBuf[0] ? nameBuf : ReadRecordName(tpl.characterRecord);

        Address begin = 0, end = 0;
        if (Read(fm + FmOffset::TraitSlotsBegin, begin) && Read(fm + FmOffset::TraitSlotsEnd, end) && begin && end >= begin)
        {
            const std::size_t count = (end - begin) / sizeof(TraitSlot);
            for (std::size_t i = 0; i < count && i < 256; ++i)
            {
                TraitSlot slot{};
                if (Read(begin + i * sizeof(TraitSlot), slot) && slot.picker)
                    tpl.traitPickers.push_back(slot.picker);
            }
        }

        tpl.valid = true;
        g_savedTemplate = std::move(tpl);
        g_lastAction = "Template saved: " + g_savedTemplate.displayName + " (" + std::to_string(g_savedTemplate.traitPickers.size()) + " pickers).";
        return true;
    }

    bool HasSavedTemplate()
    {
        return g_savedTemplate.valid;
    }

    std::string GetTemplateSummary()
    {
        if (!g_savedTemplate.valid)
            return "No template saved.";
        return g_savedTemplate.displayName + " [" + ReadRecordName(g_savedTemplate.characterRecord) + ", " +
            std::to_string(g_savedTemplate.traitPickers.size()) + " traits]";
    }

    bool CloneTemplateToTarget(bool makeFollower, bool makeBodyguard, bool allowOverlordUnsafe)
    {
        if (!g_savedTemplate.valid)
        {
            g_lastAction = "Save or convert a Boss Captain first to create a template.";
            return false;
        }

        const Address dst = g_targetCaptain.load();
        if (dst == g_savedTemplate.sourceFactionMember)
        {
            g_lastAction = "Select ANOTHER captain in the Army menu, capture them, and then click Clone!";
            return false;
        }

        bool isCaptainRow = false;
        if (!ValidateTargetForMutation(dst, allowOverlordUnsafe, g_lastAction, isCaptainRow))
            return false;

        const bool ok = ApplyFullBossRecipe(
            dst,
            g_savedTemplate.characterRecord,
            g_savedTemplate.combatTreeRecord,
            g_savedTemplate.personalityRecord,
            g_savedTemplate.roleRecord,
            g_savedTemplate.tribeRecord,
            g_savedTemplate.rarityRecord,
            g_savedTemplate.nameStringIdHash,
            g_savedTemplate.traitPickers,
            makeFollower,
            makeBodyguard,
            isCaptainRow);

        if (!ok)
        {
            g_lastAction = "Failed to clone template to target captain.";
            return false;
        }

        // If source SMCStorage is still alive and readable, copy exact visual look overrides as well
        Address srcSmc = 0, dstSmc = 0;
        auto fnSmcCopy = ResolveFn<void(__fastcall*)(void*, void*)>(Rva::SMCCopy);
        if (fnSmcCopy &&
            IsReadable(g_savedTemplate.sourceFactionMember + FmOffset::SMCStorage, sizeof(Address)) &&
            Read(g_savedTemplate.sourceFactionMember + FmOffset::SMCStorage, srcSmc) && srcSmc &&
            Read(dst + FmOffset::SMCStorage, dstSmc) && dstSmc)
        {
            fnSmcCopy(reinterpret_cast<void*>(dstSmc), reinterpret_cast<void*>(srcSmc));
        }

        RefreshArmyUI(dst);
        auto fnGetBgSlot = ResolveFn<std::int32_t(__fastcall*)(void*)>(Rva::GetBodyguardSlot);
        const std::int32_t finalBgSlot = fnGetBgSlot ? fnGetBgSlot(reinterpret_cast<void*>(dst)) : -1;
        if (makeBodyguard && isCaptainRow && finalBgSlot < 0)
            g_lastAction = "Cloned (" + g_savedTemplate.displayName + "), but Bodyguard slot=-1!";
        else
            g_lastAction = "Captain cloned (" + g_savedTemplate.displayName + ")! Bodyguard slot=" + std::to_string(finalBgSlot);
        CF_LOG_VERBOSE("Captain Forms: %s (dst=0x%llx)", g_lastAction.c_str(), static_cast<unsigned long long>(dst));
        return true;
    }

    bool SummonActiveBossNow()
    {
        if (!g_origQueueFmSpawn)
        {
            g_lastAction = "QueueFmSpawn hook is not installed yet.";
            return false;
        }

        const Address preferredChar = (g_selectedBossPreset == static_cast<int>(BossPreset::Castamir))
            ? g_tgRecords.charCastamir
            : ((g_selectedBossPreset == static_cast<int>(BossPreset::Idril))
            ? g_tgRecords.charIdril
            : ((g_selectedBossPreset == static_cast<int>(BossPreset::Baranor))
            ? g_tgRecords.charBaranor
            : ((g_selectedBossPreset == static_cast<int>(BossPreset::Annatar))
                ? g_tgRecords.charAnnatar
            : ((g_selectedBossPreset == static_cast<int>(BossPreset::SauronWar))
                ? g_tgRecords.charSauronWar
                : ((g_selectedBossPreset == static_cast<int>(BossPreset::Hammerhand))
                    ? g_tgRecords.charHelm
                    : ((g_selectedBossPreset == static_cast<int>(BossPreset::Suladan))
                        ? g_tgRecords.charSuladan
                        : ((g_selectedBossPreset == static_cast<int>(BossPreset::NazgulSisters))
                            ? g_tgRecords.charTwin1
                            : ((g_selectedBossPreset == static_cast<int>(BossPreset::Isildur))
                                ? g_tgRecords.charIsildur
                                : ((g_selectedBossPreset == static_cast<int>(BossPreset::WitchKing))
                                    ? g_tgRecords.charWitchKing
                                    : g_tgRecords.charBalrog)))))))));
        Address fm = FindActiveBossBodyguardFm(preferredChar);
        if (!fm)
        {
            const Address captured = g_targetCaptain.load();
            Address charRec = 0, spawned = 0;
            if (captured && IsReadable(captured, 0x528) &&
                Read(captured + FmOffset::CharacterRecord, charRec) &&
                ContainsPtr(g_tgRecords.whitelistedBossModels, charRec) &&
                Read(captured + FmOffset::SpawnedChar, spawned) && spawned == 0)
            {
                fm = captured;
            }
        }
        if (!fm)
        {
            g_lastAction = "No eligible unspawned Boss (TG/WK/Isildur/Sisters/Suladan/Helm) found in this region.";
            return false;
        }

        const Address base = g_gameBase.load();
        Address charRec = 0;
        Read(fm + FmOffset::CharacterRecord, charRec);
        if (void* mgr = GetLiveBundleMgr())
        {
            auto fnGetBundle = ResolveFn<void*(__fastcall*)(void*)>(Rva::GetCharacterBundle);
            if (fnGetBundle && charRec)
            {
                if (Address bundleAddr = reinterpret_cast<Address>(fnGetBundle(reinterpret_cast<void*>(charRec))))
                    RequestBundleIfNeeded(mgr, bundleAddr, 50, "DirectSummonButton");
            }
        }
        EnsureAllBossWeaponDynamicBundles("DirectSummonButton", 50);

        Address playerBegin = 0, playerEnd = 0, playerEntity = 0;
        if (!base || !Read(base + Rva::GlobalPlayerEntityBegin, playerBegin) ||
            !Read(base + Rva::GlobalPlayerEntityEnd, playerEnd) ||
            !playerBegin || playerBegin >= playerEnd ||
            !Read(playerBegin, playerEntity) || !playerEntity)
        {
            g_lastAction = "Player not found in open world (close menus and enter the map).";
            return false;
        }

        Address clientShell = 0, subMgr = 0, spawnQueue = 0;
        if (!Read(base + Rva::GlobalGameClientShell, clientShell) || !clientShell ||
            !Read(clientShell + 0x778, subMgr) || !subMgr ||
            !Read(subMgr + 0x30, spawnQueue) || !spawnQueue)
        {
            g_lastAction = "SpawnQueue (GameClientShell+0x778+0x30) is currently unavailable.";
            ModLoader::LogAPI::GetSingleton()->Log(
                "Captain Forms: DirectSummon falhou shell=0x%llx sub=0x%llx queue=0x%llx",
                static_cast<unsigned long long>(clientShell),
                static_cast<unsigned long long>(subMgr),
                static_cast<unsigned long long>(spawnQueue));
            return false;
        }

        auto fnPosCopy = ResolveFn<float*(__fastcall*)(void*, float*)>(Rva::PositionCopyFromObject);
        if (!fnPosCopy)
            return false;

        float posRot[16]{};
        fnPosCopy(reinterpret_cast<void*>(playerEntity), posRot);
        char emptyStr[32]{};
        void* req = g_origQueueFmSpawn(
            reinterpret_cast<void*>(spawnQueue),
            reinterpret_cast<void*>(fm),
            posRot,
            emptyStr,
            nullptr,
            0,
            0);

        const std::string charName = ReadRecordName(charRec);
        g_lastAction = req
            ? (charName + " queued to spawn beside the player!")
            : "QueueFmSpawn returned nullptr when attempting to summon.";
        CF_LOG_VERBOSE(
            "Captain Forms: DirectSummon fm=0x%llx (%s) pos=(%.1f,%.1f,%.1f) req=0x%llx",
            static_cast<unsigned long long>(fm),
            charName.c_str(),
            posRot[0], posRot[1], posRot[2],
            static_cast<unsigned long long>(reinterpret_cast<Address>(req)));
        return req != nullptr;
    }

    int& SelectedBossPreset() { return g_selectedBossPreset; }
    int& SelectedClass() { return g_selectedClass; }
    char* ClassFilter() { return g_filter; }
    int& SelectedLookSlot() { return g_selectedLookSlot; }
    int& SelectedLookEntry() { return g_selectedLookEntry; }
    char* LookFilter() { return g_lookFilter; }
}
