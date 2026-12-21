import json
import re
import unittest
from unittest.mock import patch
import app as module

PREFS = {'country': 'FI', 'audio': ['EN'], 'subtitles': ['FI'], 'services': ['Netflix']}


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.app = module.app
        self.app.config.update(TESTING=True)
        self.client = self.app.test_client()
        patch.object(module, 'APP_PASSWORD', '').start()
        self.addCleanup(patch.stopall)

    def token(self, prefs=PREFS):
        return self.client.post('/preferences', json=prefs).get_json()['install_token']

    def test_saving_returns_a_start_link_that_follows_changes(self):
        first = self.token()
        second = self.token({**PREFS, 'audio': ['JA']})
        self.assertNotEqual(first, second)
        self.assertEqual(module.preferences_from_install_token(second)['audio'], ['JA'])
        html = self.client.get('/').get_data(as_text=True)
        page_token = re.search(r'/manifest\.webmanifest\?p=([^"]+)"', html).group(1)
        self.assertEqual(module.preferences_from_install_token(page_token)['audio'], ['JA'])

    def test_manifest_starts_the_app_with_preferences(self):
        token = self.token()
        data = json.loads(self.client.get(f'/manifest.webmanifest?p={token}').get_data(as_text=True))
        self.assertEqual(data['start_url'], f'/?install={token}')
        self.assertEqual(json.loads(self.client.get('/manifest.webmanifest?p=forged').get_data(as_text=True))['start_url'], '/')

    def test_first_launch_adopts_preferences_once(self):
        token = self.token()
        app_client = self.app.test_client()  # The installed app has its own cookies.
        response = app_client.get(f'/?install={token}')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, '/')
        with app_client.session_transaction() as session:
            self.assertEqual(session['preferences'], PREFS)
        # Later changes inside the app are kept when it opens again from the same link.
        app_client.post('/preferences', json={**PREFS, 'services': []})
        app_client.get(f'/?install={token}')
        with app_client.session_transaction() as session:
            self.assertEqual(session['preferences']['services'], [])

    def test_forged_or_invalid_token_is_ignored(self):
        signed_bad = module._install_signer.dumps({'p': {'country': 'XX'}})
        for token in ('forged', signed_bad):
            fresh = self.app.test_client()
            fresh.get(f'/?install={token}')
            with fresh.session_transaction() as session:
                self.assertNotIn('preferences', session)

    def test_other_query_survives_token_removal(self):
        token = self.token()
        response = self.app.test_client().get(f'/?install={token}&action=search&title=matrix')
        self.assertEqual(response.location, '/?action=search&title=matrix')

    def logged_in_token(self, password='secret'):
        client = self.app.test_client()
        with patch.object(module, 'APP_PASSWORD', password):
            client.post('/login', data={'password': password, 'next': '/'})
            client.post('/preferences', json=PREFS)
            html = client.get('/').get_data(as_text=True)
        return re.search(r'/manifest\.webmanifest\?p=([^"]+)"', html).group(1)

    def test_start_link_carries_the_login(self):
        token = self.logged_in_token()
        with patch.object(module, 'APP_PASSWORD', 'secret'):
            installed = self.app.test_client()
            self.assertEqual(installed.get(f'/?install={token}').location, '/')
            self.assertEqual(installed.get('/').status_code, 200)  # Logged in, no password page.
            with installed.session_transaction() as session:
                self.assertEqual(session['preferences'], PREFS)
            data = json.loads(installed.get(f'/manifest.webmanifest?p={token}').get_data(as_text=True))
            self.assertEqual(data['start_url'], f'/?install={token}')

    def test_changing_the_password_cancels_old_links(self):
        token = self.logged_in_token('old')
        with patch.object(module, 'APP_PASSWORD', 'new'):
            stranger = self.app.test_client()
            self.assertIn('/login', stranger.get(f'/?install={token}').location)

    def test_login_marker_does_not_reveal_the_password(self):
        token = self.logged_in_token('hunter2')
        payload = module._install_signer.loads(token)
        self.assertNotIn('hunter2', json.dumps(payload))
        self.assertNotEqual(payload['a'], module.hashlib.sha256(b'hunter2').hexdigest()[:16])

    def test_link_without_login_still_asks_for_the_password(self):
        token = self.token()  # Saved while no password was set.
        with patch.object(module, 'APP_PASSWORD', 'secret'):
            self.assertIn('/login', self.app.test_client().get(f'/?install={token}').location)

    def test_password_page_keeps_the_start_link(self):
        token = self.token()
        with patch.object(module, 'APP_PASSWORD', 'secret'):
            fresh = self.app.test_client()
            gate = fresh.get(f'/?install={token}')
            self.assertIn('next=/?install%3D', gate.location)
            done = fresh.post('/login', data={'password': 'secret', 'next': f'/?install={token}'})
            self.assertEqual(done.location, f'/?install={token}')
            outside = fresh.post('/login', data={'password': 'secret', 'next': 'https://evil.example/'})
            self.assertEqual(outside.location, '/')


if __name__ == '__main__':
    unittest.main()
