'use strict';
// One Light / Dark choice for the admin and for SWIRL's search pages
// (Galaxy), with both controls kept.
//
// The two keep their choice in the same browser storage: Django's admin under
// "theme" ("light", "dark" or "auto"), Galaxy under "isDark" ("Light" or
// "Dark"). When the admin's control is used, write Galaxy's value as well, so
// Galaxy opens in the same theme. Galaxy writes "theme" when its own control
// is used.
//
// Only a click on the control does this. Opening a page writes nothing, so
// two choices that differ today stay as they are until one control is used.
// Galaxy has no "auto"; it gets what the operating system prefers.
{
    const GALAXY_KEY = 'isDark';
    const ADMIN_KEY = 'theme';

    function galaxyValue(adminTheme) {
        if (adminTheme === 'dark') {
            return 'Dark';
        }
        if (adminTheme === 'light') {
            return 'Light';
        }
        return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'Dark' : 'Light';
    }

    // Django's own handler sits on the button and has stored the new setting
    // by the time the click reaches the document.
    document.addEventListener('click', function(event) {
        const target = event.target;
        if (!target || typeof target.closest !== 'function' || !target.closest('.theme-toggle')) {
            return;
        }
        try {
            localStorage.setItem(GALAXY_KEY, galaxyValue(localStorage.getItem(ADMIN_KEY)));
        } catch (error) {
            // Storage is unavailable: the admin's own choice still applies.
        }
    });
}
