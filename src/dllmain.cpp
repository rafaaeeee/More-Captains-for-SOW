#include "mod.h"

MODLOADERAPI OnRegisterLogAPI(ModLoader::LogAPI* api)
{
	ModLoader::LogAPI::Init(api);
}

MODLOADERAPI OnRegisterMenuAPI(ModLoader::MenuAPI* api)
{
	ModLoader::MenuAPI::Init(api);
}

MODLOADERAPI OnPluginLoad(ModLoader::PluginAPI* api)
{
	api->RegisterPlugin("Captain Forms", "CaptainForms", { 0, 6, 2 }, "Boss Captains converter (Tar-Goroth Balrog & Witch-king of Angmar), zero-VirtualQuery Conquest preload/repair, staggered Siege 0x41B6B4 leash, and model/weapon tools.");

	std::thread(Mod::InitalizeMod).detach();
}

MODLOADERAPI OnPluginUnload()
{
	Mod::DisableMod();
}
