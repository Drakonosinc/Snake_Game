import importlib
import os
import sys
import tempfile
import unittest
import warnings

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SRC_DIR = os.path.join(BASE_DIR, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import pygame
from Game.Snake_Game import Snake_Game
from pyforgeai import build_model, genetic_algorithm, load_model, save_model, wrap_model


class TestSnakeGame(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = Snake_Game()

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def setUp(self):
        self.game.mode_game = {"Training AI": False, "Player": True, "AI": False}
        self.game.reset(True)
        self.game.main = -1

    def test_spritesheets_generated_on_disk(self):
        expected = [
            "head_snake_idle_strip8.png",
            "head_snake_boost_strip8.png",
            "head_snake_hit_strip6.png",
            "body_snake_idle_strip8.png",
            "apple_idle_strip8.png",
            "apple_spin_strip12.png",
        ]
        for fname in expected:
            full = os.path.join(self.game.spritesheet_dir, fname)
            self.assertTrue(os.path.exists(full), f"Missing spritesheet: {fname}")
            surf = pygame.image.load(full)
            self.assertGreater(surf.get_width(), surf.get_height())

    def test_player_move_reset_immutability_and_trail(self):
        p = self.game.player
        initial_body_coords = [(b.x, b.y) for b in p.body]
        for _ in range(5):
            p.move()
        self.assertGreater(len(p.trail.points), 0)
        p.add_segment()
        self.assertEqual(len(p.body), 5)

        p.reset()
        self.assertEqual(len(p.body), 4)
        self.assertEqual([(b.x, b.y) for b in p.body], initial_body_coords)

    def test_apple_pickup_and_death_fx(self):
        p = self.game.player
        self.game.fruit.rect.topleft = p.rect_head.topleft
        self.game.collision()
        self.assertEqual(p.score, 1)
        self.assertGreater(len(self.game.particles.particles), 0)
        self.assertGreater(len(self.game.shockwaves.rings), 0)

        # Trigger death FX
        self.game.mode_game = {"Training AI": True, "Player": False, "AI": False}
        self.game.handle_collision(p, -10)
        self.assertFalse(p.active)
        self.assertGreater(self.game.screen_shake.intensity, 0.0)

    def test_ai_state_and_pytorch_tensorflow_inference(self):
        state = self.game.ai_handler.get_state()
        self.assertEqual(state.shape, (13,))

        pt_model = wrap_model(build_model("Pytorch", 13, 4))
        tf_model = wrap_model(build_model("Tensorflow", 13, 4))

        self.game.ai_handler.actions_AI(pt_model)
        self.game.ai_handler.actions_AI(tf_model)

        # Verify AI cannot reverse 180 degrees from RIGHT to LEFT immediately
        self.game.player.direction = "RIGHT"
        self.game.ai_handler.AI_actions([0.0, 0.0, 10.0, 0.0])  # action 2 = LEFT
        self.assertEqual(self.game.player.direction, "RIGHT")

    def test_qlearning_env_and_draw(self):
        ql_mod = importlib.import_module("AI.Q-learning")
        env = ql_mod.SnakeEnv(game=self.game, render=False)
        state = env.reset()
        self.assertEqual(state.shape, (13,))
        next_state, reward, done = env.step(0)
        self.assertEqual(next_state.shape, (13,))
        self.assertIsInstance(reward, float)
        self.assertIsInstance(done, bool)

        # Verify visual draw executes cleanly across all 4 directions
        for d in ("RIGHT", "UP", "LEFT", "DOWN"):
            self.game.player.direction = d
            self.game.draw()

    def test_menus_and_navigation(self):
        self.assertIn("decrease_food_button", self.game.visuals_menu.buttons)
        self.assertIn("increase_food_button", self.game.visuals_menu.buttons)

        btn_back = self.game.options_menu.buttons["back"]
        cb = btn_back.commands[0]

        self.game.main = 3
        self.game.change_mains({"main": 4, "fade_in": False})
        self.assertEqual(self.game.previous_menu, 3)
        cb()
        self.assertEqual(self.game.main, 3)

        # Render all 9 retro-modern menus
        for menu_id in range(9):
            self.game.main = menu_id
            self.game.draw_interfaces()

    def test_live_neural_network_training_background(self):
        self.game.mode_game = {"Training AI": True, "Player": False, "AI": False}
        self.game.main = -1
        model = build_model("Pytorch", 13, 4, hidden_sizes=[128, 64])
        self.game.models = model
        self.game.type_mode()
        self.assertIsNotNone(model.layer_activations)
        self.assertEqual([len(layer) for layer in model.layer_activations], [13, 128, 64, 4])
        self.game.draw()

    def test_load_and_save_model_v2(self):
        self.assertIsNotNone(self.game.model_training)
        with tempfile.TemporaryDirectory() as tmp_dir:
            for backend in ("pytorch", "tensorflow"):
                model = build_model(backend, 13, 4)
                ckpt_path = os.path.join(tmp_dir, f"test_{backend}.pyforge")
                saved = save_model(model, ckpt_path)
                self.assertTrue(saved)
                loaded = load_model(ckpt_path, backend=backend, input_size=13, output_size=4)
                self.assertIsNotNone(loaded)

    def test_genetic_and_qlearning_trainers_v2(self):
        best_ga = genetic_algorithm(
            target=lambda _m: 1.0,
            input_size=13,
            output_size=4,
            generations=1,
            population_size=2,
            num_trials=1,
            type_model="pytorch",
            verbose=False,
        )
        self.assertIsNotNone(best_ga)

        ql_mod = importlib.import_module("AI.Q-learning")
        best_dqn = ql_mod.train_dqn(episodes=1, game=self.game, framework="pytorch", render=False)
        self.assertIsNotNone(best_dqn)
        self.assertIsNotNone(self.game.models)

    def test_ai_handler_raw_pytorch_and_tensorflow_models(self):
        for backend in ("Pytorch", "Tensorflow"):
            raw_model = build_model(backend, 13, 4)
            self.game.ai_handler.actions_AI(raw_model)
            self.assertIsNotNone(raw_model.layer_activations)

    def test_ui_event_pipeline_no_deprecation_warnings(self):
        self.game.main = 0
        self.game.draw_interfaces()
        play_btn = self.game.main_menu.buttons["play"]
        pos = play_btn.rect.center

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", DeprecationWarning)
            self.game.handle_menu_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"button": 1, "pos": pos}))
            self.game.draw_interfaces()
            self.game.handle_menu_event(pygame.event.Event(pygame.MOUSEBUTTONUP, {"button": 1, "pos": pos}))
            self.assertEqual(self.game.main, 2)

            # ScrollBar on Menu_AI must not receive events while on MainMenu
            self.game.main = 0
            self.game.scroll.set_value(0.0, trigger_callback=False)
            self.game.handle_menu_event(pygame.event.Event(pygame.MOUSEWHEEL, {"x": 0, "y": -2}))
            self.assertEqual(self.game.scroll.get_value(), 0.0)

        pyforgeui_deprecations = [
            w for w in caught if issubclass(w.category, DeprecationWarning) and "pyforgeui" in str(w.filename)
        ]
        self.assertEqual(pyforgeui_deprecations, [])

    def test_trail_clears_on_screen_wrap(self):
        p = self.game.player
        p.move()
        p.move()
        self.assertGreaterEqual(len(p.trail.points), 2)

        # Simulate wraparound across the full screen width
        p.rect_head.x = self.game.WIDTH - 5
        for seg in p.body:
            seg.x = self.game.WIDTH - 5
        p.move()
        self.assertEqual(len(p.trail.points), 1)

    def test_key_rebind_non_printable_key(self):
        orig_keys = dict(self.game.config.config_keys)
        try:
            self.game.main = 6
            km = self.game.keys_menu
            btn = km.buttons_keys["up1_button"]
            km._change_keys("key_up", "Name_key1", btn)
            handled = self.game.handle_menu_event(
                pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_UP, "unicode": ""})
            )
            self.assertTrue(handled)
            self.assertEqual(self.game.config.config_keys["Name_key1"], "UP")
            self.assertEqual(btn.text, "UP")
        finally:
            self.game.config.config_keys = orig_keys
            self.game.keys_menu.setup_buttons()


if __name__ == "__main__":
    unittest.main(verbosity=2)
