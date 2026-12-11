import 'package:flutter/material.dart';
import 'package:google_sign_in/google_sign_in.dart';
import '../core/api.dart';
import '../core/format.dart';
import '../core/scope.dart';
import '../widgets/common.dart';

/// Optional override: flutter run --dart-define=GOOGLE_SERVER_CLIENT_ID=xxxx.apps.googleusercontent.com
const _serverClientOverride = String.fromEnvironment('GOOGLE_SERVER_CLIENT_ID');

class SignInScreen extends StatefulWidget {
  const SignInScreen({super.key});
  @override
  State<SignInScreen> createState() => _SignInScreenState();
}

class _SignInScreenState extends State<SignInScreen> {
  bool _busy = false;
  String? _err;

  Future<void> _run(Future<void> Function() fn) async {
    setState(() { _busy = true; _err = null; });
    try {
      await fn();
    } on ApiError catch (e) {
      if (mounted) setState(() => _err = e.message);
    } catch (e) {
      if (mounted) setState(() => _err = 'Sign-in did not complete. Please try again.');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _google() => _run(() async {
        final s = SessionScope.of(context);
        final id = _serverClientOverride.isNotEmpty ? _serverClientOverride : (s.googleClientIds.isNotEmpty ? s.googleClientIds.first : null);
        if (id == null) throw ApiError(0, 'setup', 'Google sign-in is not set up on the server yet.');
        final g = GoogleSignIn(scopes: const ['email', 'profile'], serverClientId: id);
        final acc = await g.signIn();
        if (acc == null) return; // the person closed the Google window
        final tok = (await acc.authentication).idToken;
        if (tok == null) throw ApiError(0, 'google', 'Google did not return a sign-in token. Please try again.');
        await s.signInWithGoogle(tok);
      });

  @override
  Widget build(BuildContext context) {
    final s = SessionScope.of(context);
    final p = Palette.of(context);
    final head = s.brand['headline']?.toString() ?? 'Every great stock pick starts with the business.';
    final subl = s.brand['subline']?.toString() ?? '';
    return Scaffold(
      body: SafeArea(
        child: ListView(padding: const EdgeInsets.all(20), children: [
          const SizedBox(height: 24),
          Row(children: [
            Icon(Icons.grid_view_rounded, color: p.accent, size: 30),
            const SizedBox(width: 8),
            Text.rich(TextSpan(children: [
              TextSpan(text: 'Stock', style: TextStyle(color: p.text)),
              TextSpan(text: 'Matrix', style: TextStyle(color: p.accent)),
            ]), style: const TextStyle(fontSize: 26, fontWeight: FontWeight.w800)),
          ]),
          const SizedBox(height: 28),
          Text(head, style: const TextStyle(fontSize: 28, height: 1.15, fontWeight: FontWeight.w800)),
          const SizedBox(height: 12),
          Text(subl, style: TextStyle(fontSize: 16, color: p.muted)),
          const SizedBox(height: 28),
          if (_err != null) Notice(_err!, tone: Tone.bad),
          FilledButton.icon(onPressed: _busy ? null : _google, icon: const Icon(Icons.login), label: const Text('Continue with Google')),
          if (s.devAuth) ...[
            const SizedBox(height: 10),
            OutlinedButton(onPressed: _busy ? null : () => _run(s.devSignIn), child: const Text('Continue as local guest (development)')),
          ],
          if (_busy) const Padding(padding: EdgeInsets.only(top: 16), child: Center(child: CircularProgressIndicator())),
          const SizedBox(height: 28),
          Sub(s.disclaimerText),
        ]),
      ),
    );
  }
}
