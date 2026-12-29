import unittest

from ghost_trail import SLACK, inspect_document


URL = "https://slack.com/api/files.upload"


class VariableTargets(unittest.TestCase):
    def test_php_request_targets(self):
        setup = f"$endpoint = '{URL}';\n"
        for call, expected in (
            ("$r = $client->post($endpoint, $form);", "review"),
            ("curl_setopt($handle, CURLOPT_URL, $endpoint);", "review"),
            ("// Deprecated\n$client->post($endpoint);", "history"),
            ("$client->post($ENDPOINT);", "unclear"),
            ("$endpoint = $replacement;\n$client->get($endpoint);", "unclear"),
            ("$client->post($new, $endpoint);", "unclear"),
            ("curl_setopt($handle, CURLOPT_POSTFIELDS, $endpoint);", "unclear"),
        ):
            with self.subTest(call=call):
                self.assertEqual(inspect_document(setup + call, rule=SLACK)["status"], expected)

    def test_shell_target(self):
        setup = f"ENDPOINT='{URL}'\n"
        for call, expected in (
            ('curl -X POST "$ENDPOINT"', "review"),
            ('curl --url=${ENDPOINT}', "review"),
            ('curl -F file=@sample \\\n  "${ENDPOINT}" | jq .', "review"),
            ('# Deprecated\ncurl $ENDPOINT', "history"),
            ('curl -H "$ENDPOINT" https://example.org', "unclear"),
            ('curl --data $ENDPOINT https://example.org', "unclear"),
            ('curl --referer "${ENDPOINT}" https://example.org', "unclear"),
            ("curl '$ENDPOINT'", "unclear"),
            ('curl "${ENDPOINT}/new"', "unclear"),
            ('ENDPOINT=$other\ncurl "$ENDPOINT"', "unclear"),
            ('echo curl "$ENDPOINT"', "unclear"),
        ):
            with self.subTest(call=call):
                self.assertEqual(inspect_document(setup + call, rule=SLACK)["status"], expected)

    def test_request_options_passed_immediately_to_client(self):
        setup = f'const target = "{URL}";\n'
        for call, expected in (
            ("const opts = {url: target, form: {file: {metadata: {title: name}}}};\nrequest.post(opts, done)", "review"),
            ("const opts = {url: target}; await axios(opts)", "review"),
            ("const opts = {url: target}; request.post(other, opts)", "unclear"),
            ("const opts = {url: target, url: current}; request.post(opts)", "unclear"),
            ("const opts = {url: target, url}; request.post(opts)", "unclear"),
            ("const opts = {url: target, ...extra}; request.post(opts)", "unclear"),
            ("const opts = {url: target}; opts.url = current; request.post(opts)", "unclear"),
            ("const opts = {body: {url: target}}; request.post(opts)", "unclear"),
        ):
            with self.subTest(call=call):
                self.assertEqual(inspect_document(setup + call, rule=SLACK)["status"], expected)
