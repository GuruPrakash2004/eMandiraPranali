<?php
// Build a one-time sign-in link to the migration/dashboard module. Call it on the server when the menu item is clicked:
//   header('Location: ' . md_module_link($user['id'], $user['name'], $user['roles'], '/transfer'));
function md_b64(string $s): string { return rtrim(strtr(base64_encode($s), '+/', '-_'), '='); }

function md_module_link(string $userId, string $name, array $roles, string $page = '/', array $theme = []): string {
    $secret = getenv('MD_LINK_SECRET');            // the contents of secrets/link-secret
    $base = '/analytics';                          // base_path in config/settings.toml
    $payload = ['sub' => $userId, 'name' => $name, 'roles' => array_values($roles),
                'exp' => time() + 120, 'jti' => bin2hex(random_bytes(16))];
    if ($theme) { $payload['theme'] = $theme; }
    $head = md_b64(json_encode(['alg' => 'HS256', 'typ' => 'JWT']));
    $body = md_b64(json_encode($payload));
    $sig = md_b64(hash_hmac('sha256', "$head.$body", $secret, true));
    return $base . '/auth?t=' . "$head.$body.$sig" . '&next=' . rawurlencode($base . $page);
}
