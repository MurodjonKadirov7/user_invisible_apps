import { registry } from "@web/core/registry";

/**
 * Reload the menu tree of every open tab of a user whose "Invisible Apps"
 * list just changed. Without this the webclient keeps the menus loaded at
 * page start, so a freshly hidden app stays visible on the home screen and
 * findable from the keyboard search until the user reloads the page.
 */
export const userInvisibleAppsMenusWatchService = {
    dependencies: ["bus_service", "menu"],
    start(env, { bus_service, menu }) {
        bus_service.subscribe("user_invisible_apps.menus_changed", () => menu.reload());
        bus_service.start();
    },
};

registry
    .category("services")
    .add("user_invisible_apps.menus_watch", userInvisibleAppsMenusWatchService);
