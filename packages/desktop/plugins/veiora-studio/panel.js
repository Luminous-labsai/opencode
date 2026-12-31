// Lazily loaded UI panel for Veiora Studio (Luminous Labs Intelligence).
// Strictly matches verified opencode.d.ts signatures & theme tokens.

const ui = require("@opencode/ui");

const AGENTS = [
    ["planner", "Primary", "Breaks AAA/arcade goals into modular spline, PCG & plugin tasks"],
    ["builder", "Subagent", "Blender 4.2 bpy, UE 5.4 UnrealEditor-Cmd, Unity 6.0 CLI"],
    ["physics", "Subagent", "Fixed substeps, CCD, Pacejka slip curves, CoM Z < 0, camera FOV"],
    ["qa", "Read-only", "Invariant gatekeeper, crash logs, draw-call & telemetry audit"],
];

const QUICK_PROMPTS = [
    [
        "Blender 4.2 Modular Road GLB",
        "Use veiora_rag_search(engine='blender', version='4.2'). Build a 10m x 7m modular road with curbs, apply scale (1,1,1), check Vector safely, UV-unwrap, export GLB via --python-exit-code 1.",
    ],
    [
        "UE 5.4 Night Mountain Pass PCG",
        "Use veiora_rag_search(engine='ue5', version='5.4'). Design a Landscape Spline road (750cm wide) with PCG foliage scatter, road exclusion Difference node, streetlights, and HISM/Nanite.",
    ],
    [
        "UE 5.4 Chaos Drift Sedan",
        "Use veiora_rag_search(engine='physics'). Configure a Chaos Vehicle with async substepping, CCD, CoM Z = -18cm, front/rear slip curves, damping zeta 0.55, and dynamic FOV.",
    ],
    [
        "Unity 6.0 Endless Runner",
        "Use veiora_rag_search(engine='unity', version='6.0'). Build a 3-lane runner controller with object pooling, FixedUpdate physics, coyote time (0.10s), jump buffer (0.12s), and GameOver/Restart.",
    ],
];

function sectionTitle(label) {
    return ui.text(label, { size: 11, weight: "semibold", color: "text-muted" });
}

function renderCard(children) {
    return ui.box(
        { pad: 10, radius: 8, fill: "surface-1", border: "border-weak", borderWidth: 1, gap: 4 },
        children
    );
}

exports.render = function (_view, props) {
    const sid = props && props.sessionId ? String(props.sessionId) : "No active session";

    const stackCard = renderCard([
        ui.text("VEIORA STUDIO", { size: 16, weight: "semibold", color: "text-strong" }),
        ui.text("Luminous Labs Intelligence  |  Rule-Bound Game-Dev Desktop", { size: 12, color: "text-muted" }),
        ui.divider(),
        ui.text("Model      : Luminous-Labs/Veiora (30B · L24 WSP + Identity)", { size: 12, color: "text-base" }),
        ui.text("RAG Brain  : Veiora-RAG-v1.2 (892 chunks · Blender/UE5/Unity/Physics)", { size: 12, color: "text-base" }),
        ui.text("Session    : " + sid, { size: 11, color: "text-muted" }),
    ]);

    const agentRows = AGENTS.map((row) =>
        renderCard([
            ui.text(row[0] + "  [" + row[1] + "]", { size: 12, weight: "semibold", color: "text-strong" }),
            ui.text(row[2], { size: 11, color: "text-muted" }),
        ])
    );

    const promptRows = QUICK_PROMPTS.map((item) =>
        renderCard([
            ui.text(item[0], { size: 12, weight: "semibold", color: "text-strong" }),
            ui.code({ content: item[1] }),
        ])
    );

    const ruleCard = renderCard([
        ui.text("1. Search veiora_rag_search before writing engine code.", { size: 11, color: "text-base" }),
        ui.text("2. Metric SI scale: UE5=1cm, Unity/Blender=1m.", { size: 11, color: "text-base" }),
        ui.text("3. Physics strictly in fixed/substepped ticks + CCD (>144 km/h).", { size: 11, color: "text-base" }),
        ui.text("4. Slip curves + CoM Z below axles (no flat textbook friction).", { size: 11, color: "text-base" }),
    ]);

    return ui.col(
        { gap: 12, pad: 14 },
        [
            stackCard,
            sectionTitle("SPECIALIST AGENTS"),
            ui.col({ gap: 6 }, agentRows),
            sectionTitle("CORE INVARIANTS"),
            ruleCard,
            sectionTitle("QUICK-START PROMPTS (COPY TO COMPOSER)"),
            ui.col({ gap: 6 }, promptRows),
            ui.text("Shortcut: Mod+Shift+V  |  Slash: /veiora", { size: 11, color: "text-muted" }),
        ]
    );
};
