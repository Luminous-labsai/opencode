// Veiora Studio built-in plugin (Luminous Labs Intelligence).
// Registers /veiora (Mod+Shift+V) and lazily loads panel.js only when opened.

const plugin = require("@opencode/plugin");

let _panel = null;
function getPanel() {
    if (_panel === null) {
        _panel = require("./panel.js");
    }
    return _panel;
}

module.exports = plugin.defineWindow((ctx) => {
    const Layout = ctx.GetService("Layout");
    const I18n = ctx.GetService("I18n");

    ctx.AddCommand({
        id: "open",
        title: I18n.T("command.title"),
        description: I18n.T("command.description"),
        group: I18n.T("category.studio"),
        bind: "mod+shift+v",
        slash: { name: "veiora" },
        run: () => {
            Layout.TogglePanel("main");
        },
    });

    ctx.AddPanel({
        id: "main",
        title: I18n.T("panel.title"),
        render: (view, props) => getPanel().render(view, props),
    });
});
