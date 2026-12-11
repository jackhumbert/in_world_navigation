#include <Registrar.hpp>
#include <chrono>
#include <RED4ext/Scripting/Natives/Generated/game/ui/MinimapContainerController.hpp>
#include "CyberpunkMod.hpp"
#include "InWorldNavigation.hpp"
#include <RED4ext/Scripting/Natives/Generated/ink/LinePatternWidget.hpp>
#include "FlightRoute.hpp"

// After the game has updated one GPS line: the quest line (targetType 0, gpsQuestPathWidget) or the tracked POI line
// (1, gpsPlayerTrackedPathWidget)
static void AfterGPSPathUpdate(RED4ext::game::ui::MinimapContainerController *mmcc, uint8_t targetType,
                               RED4ext::ink::WidgetReference *widgetRef) {
  auto rtti = RED4ext::CRTTISystem::Get();
  // flying with Let There Be Flight: the GPS line it stands in for is drawn along its route, the other one (by
  // road) is emptied
  const int32_t flight = FlightRoute::Refresh(mmcc);
  if (flight >= 0 && widgetRef) {
    auto widget = widgetRef->widget.Lock();
    if (widget && widget->GetType() == rtti->GetClass("inkLinePatternWidget")) {
      auto *line = reinterpret_cast<RED4ext::ink::LinePatternWidget *>(widget.GetPtr());
      if (flight == targetType) {
        FlightRoute::Redraw(line, targetType == 0 ? mmcc->questMappinPoints : mmcc->poiMappinPoints);
      } else {
        line->vertexList.Clear();
      }
    }
  }
  auto fnp = InWorldNavigation::GetInstance();
  // widen first: an Int32 read straight from the one-byte value takes three bytes of stack garbage with it
  int32_t target = targetType;
  auto args = RED4ext::CStackType(rtti->GetType("Int32"), &target);
  auto stack = RED4ext::CStack(fnp, &args, 1, nullptr);
  auto update = rtti->GetClass("InWorldNavigation")->GetFunction("Update");
  if (update) {
    auto start = std::chrono::steady_clock::now();
    update->Execute(&stack);
    auto elapsed = std::chrono::duration_cast<std::chrono::microseconds>(std::chrono::steady_clock::now() - start);
    InWorldNavigation::RecordUpdate(targetType, elapsed.count());
  }
}

// void game::ui::MinimapContainerController::UpdateGPSPaths(ink::IWidgetController::UpdateContext const &)
// Until 2.5 this mod hooked UpdateGPSPath, which UpdateGPSPaths called once per line, with or without a path; 2.51
// inlined it (and skips a line that has no path), so the per-line work runs here after both lines are updated.
REGISTER_HOOK_HASH(void, 1661347149, MinimapContainerController_UpdateGPSPaths,
                   RED4ext::game::ui::MinimapContainerController *mmcc, __int64 updateContext) {
  MinimapContainerController_UpdateGPSPaths_Original(mmcc, updateContext);

  auto rtti = RED4ext::CRTTISystem::Get();
  if (mmcc->GetType() == rtti->GetClass("gameuiMinimapContainerController")) {
    AfterGPSPathUpdate(mmcc, 0, reinterpret_cast<RED4ext::ink::WidgetReference *>(mmcc->gpsQuestPathWidget));
    AfterGPSPathUpdate(mmcc, 1, reinterpret_cast<RED4ext::ink::WidgetReference *>(mmcc->gpsPlayerTrackedPathWidget));
  }
}
