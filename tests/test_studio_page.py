import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAGE = (ROOT / "devsquad" / "web" / "studio.html").read_text(encoding="utf-8")


class TestStudioPage(unittest.TestCase):
    def test_every_toolbar_menu_item_opens_a_real_panel(self):
        names = re.findall(r'role="menuitem"[^>]*data-fn="([A-Za-z_]\w*)"', PAGE)
        self.assertGreaterEqual(len(names), 16)
        for name in names:
            self.assertRegex(PAGE, rf"function {name}\s*\(", name)

    def test_menus_are_labelled_and_start_closed(self):
        for key in ("build", "quality", "tools"):
            self.assertIn(f'aria-controls="menu-{key}"', PAGE)
            self.assertRegex(PAGE, rf'id="menu-{key}" role="menu" aria-labelledby="menuBtn-{key}" hidden')

    def test_menu_actions_do_not_use_eval(self):
        # The page's Content-Security-Policy has no 'unsafe-eval', so eval or new Function would silently fail.
        self.assertNotIn("new Function(", PAGE)
        self.assertNotIn("'unsafe-eval'", PAGE)

    def test_escape_closes_any_open_panel(self):
        self.assertIn('document.querySelectorAll(".modal-overlay").forEach(m => { if (m.style.display && m.style.display !== "none") m.style.display = "none"; })', PAGE)

    def test_panels_never_squash_their_contents(self):
        # The Roadmap's Mermaid block shrank to one line inside its scrolling column before this rule
        self.assertIn('.retro-modal-box div[style*="flex-direction:column"] > *', PAGE)
        self.assertIn('class="review-split"', PAGE)

    def test_3d_view_has_views_buttons_and_keys(self):
        for view in ("overview", "desks", "meeting", "lounge", "window", "walk"):
            self.assertIn(f'data-view="{view}"', PAGE)
        for act in ("left", "right", "in", "out", "help"):
            self.assertIn(f'data-act="{act}"', PAGE)
        self.assertIn("controls.zoomToCursor = true", PAGE)

    def test_people_keep_right_instead_of_pushing_each_other_round(self):
        self.assertIn("a.offX = ease(a.offX, rx * lane", PAGE)
        self.assertNotIn("dz * 0.6", PAGE)   # the old sideways push that made two people circle

    def test_the_wall_board_desk_card_and_exports_are_wired(self):
        self.assertIn('data-view="board"', PAGE)
        self.assertIn('fetch("/api/v5/board")', PAGE)
        self.assertIn("/api/v5/desk/", PAGE)
        self.assertIn('id="office3dDesk"', PAGE)
        for kind in ("plan", "replay", "postmortem"):
            self.assertIn(f"/api/v5/export/{kind}/", PAGE)
        # The Flight Recorder shows real runs only: no made-up incident or timeline
        self.assertNotIn("payment webhook", PAGE)
        self.assertNotIn("Fallback mock timeline", PAGE)

    def test_rigged_people_ship_with_their_licence_and_fall_back_to_drawn_people(self):
        people = ROOT / "devsquad" / "web" / "models" / "people"
        looks = set(re.findall(r'"((?:Male|Female)_Adult_\d\d)"', PAGE))
        self.assertEqual(len(looks), 8)
        for name in looks | {"anim_m", "anim_f"}:
            self.assertTrue((people / f"{name}.glb").read_bytes().startswith(b"glTF"), name)
        self.assertIn("Copyright (c) Microsoft Corporation", (people / "LICENSE-Rocketbox.md").read_text())
        self.assertIn("const dressUp = a => bring(async () => {", PAGE)   # a look that doesn't load changes nothing
        self.assertIn("team.forEach(dressUp)", PAGE)
        self.assertIn("img-src 'self' data: blob:", PAGE)

    def test_know_how_tab_and_reef_tank_are_on_the_page(self):
        self.assertIn('data-tab="know"', PAGE)
        self.assertIn('v5("knowledge/brief"', PAGE)
        self.assertIn("Decisions the team took from their field guides", PAGE)
        self.assertIn('makeFish("clown")', PAGE)
        self.assertIn('makeFish("tang")', PAGE)

    def test_review_loop_and_tour_are_wired(self):
        for needle in ('v5(`ship/', '{ confirm: true }', '/lesson`', 'v5("code-review"', 'v5("research"', 'data-tab="research"', "function startTour", '"devsquad_toured"', "openShipModal('${t.task_id}')"):
            self.assertIn(needle, PAGE)

    def test_the_swarm_stands_right_below_office_hq_in_the_menu(self):
        side = PAGE[PAGE.index('<aside id="sidebar"'):PAGE.index("</aside>")]
        entries = re.findall(r'<div class="nav-item[^"]*"([^>]*)>\s*<span class="nav-icon">.*?</span> <span class="nav-text">([^<]*)</span>', side)
        self.assertEqual([name for _, name in entries][:3], ["Office HQ", "Swarm", "Session Replay"])
        swarm = dict((name, how) for how, name in entries)["Swarm"]
        for needle in ('role="button"', 'tabindex="0"', 'onclick="openSwarm()"', "event.key==='Enter'||event.key===' '", 'title="Swarm'):
            self.assertIn(needle, swarm)
        self.assertRegex(PAGE, r"function openSwarm\(\)")
        self.assertRegex(PAGE, r"function closeSwarm\(\)")

    def test_bug_swarm_is_called_bug_fixer_wherever_a_person_reads_it(self):
        for text in (PAGE, (ROOT / "README.md").read_text(encoding="utf-8"), (ROOT / "docs" / "STATUS.md").read_text(encoding="utf-8")):
            self.assertEqual(re.findall(r"(?<!/api/)bug[ -]swarm", text, re.I), [])   # the address stays
            self.assertIn("Bug fixer", text)
        self.assertIn('fetch("/api/bug-swarm"', PAGE)
        self.assertEqual(len(re.findall(r">Bug fixer</(?:span|b)>", PAGE)), 2)   # in both menus
        self.assertIn("Dispatch auto-healing</button>", PAGE)
        self.assertNotRegex(PAGE, r"(?i)healing swarm")   # in this window, Swarm means one thing

    def test_only_the_frame_itself_may_send_the_studio_a_message(self):
        # What the messages do is played through in js/inside.test.mjs
        self.assertIn("if (!swarmFrame || e.source !== swarmFrame.contentWindow || e.origin !== location.origin) return;", PAGE)
        self.assertRegex(PAGE, r'"review"\) \{[^}]*openReviewDesk\(\)')
        self.assertNotIn("sandbox=", PAGE)
        self.assertNotRegex(PAGE, r"swarmFrame\.(allow|sandbox)")

    def test_the_office_can_sleep_and_makes_again_what_its_graphics_memory_forgets(self):
        self.assertIn("window.__office3dSleep = ", PAGE)
        self.assertIn("while (swarmOpen) await officeTurn();", PAGE)   # the Swarm may be open before the office has started
        office = PAGE[PAGE.index("// 3D office. Replaces the pixel canvas"):]
        self.assertEqual(office.count("pmrem.fromScene("), 2)   # the room's light and the towers' reflections: a new one needs a place in remake() too
        self.assertRegex(office, r"function remake\(\) \{")

    def test_a_conversation_is_never_emptied_and_the_window_reconnects_by_itself(self):
        # Both are played through in a real browser: tools/swarm/check.js inside
        chat = PAGE[PAGE.index("function selectAgent("):PAGE.index("function toggleMobileSidebar(")]
        self.assertNotIn("thread.innerHTML", chat)
        self.assertEqual(len(re.findall(r"\bselectedAgentId\s*=(?!=)", PAGE)), 2)   # at the start and in selectAgent(), which brings the conversation along
        self.assertIn("setTimeout(checkDaemonConnection, 5000)", PAGE)
        self.assertEqual(PAGE.count("new EventSource("), 1)

    def test_the_three_copies_of_the_page_match(self):
        for copy in ("index.html", "docs/index.html"):
            self.assertEqual((ROOT / copy).read_text(encoding="utf-8"), PAGE, copy)


if __name__ == "__main__":
    unittest.main()
