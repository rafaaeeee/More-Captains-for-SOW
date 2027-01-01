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
	api->RegisterPlugin("Captain Forms", "CaptainForms", { 0, 14, 20 }, "Boss Captains converter (10/10 sealed + #11 General Castamir: persist GP_Castimir 0x91F31B19, fast Pit 1.97s, 1x PIT-INTRO).");

	std::thread(Mod::InitalizeMod).detach();
}

MODLOADERAPI OnPluginUnload()
{
	Mod::DisableMod();
}
