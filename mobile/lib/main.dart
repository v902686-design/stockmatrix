import 'package:flutter/material.dart';
import 'core/api.dart';
import 'core/format.dart';
import 'core/scope.dart';
import 'core/session.dart';
import 'core/theme.dart';
import 'screens/consent.dart';
import 'screens/shell.dart';
import 'screens/sign_in.dart';
import 'widgets/common.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const StockMatrixApp());
}

class StockMatrixApp extends StatefulWidget {
  const StockMatrixApp({super.key});
  @override
  State<StockMatrixApp> createState() => _StockMatrixAppState();
}

class _StockMatrixAppState extends State<StockMatrixApp> {
  late final Session session = Session(Api())..start();

  @override
  Widget build(BuildContext context) => SessionScope(
        session: session,
        child: MaterialApp(
          title: 'StockMatrix',
          debugShowCheckedModeBanner: false,
          themeMode: ThemeMode.system,
          theme: buildTheme(Palette.light, Brightness.light),
          darkTheme: buildTheme(Palette.dark, Brightness.dark),
          home: const _Gate(),
        ),
      );
}

/// Picks the first screen from the session: loading, error, sign-in, consent, or the app.
class _Gate extends StatelessWidget {
  const _Gate();
  @override
  Widget build(BuildContext context) {
    final s = SessionScope.of(context);
    if (s.loading) return const Scaffold(body: Center(child: CircularProgressIndicator()));
    if (s.error != null) {
      return Scaffold(body: SafeArea(child: Padding(padding: const EdgeInsets.all(20), child: Center(child: Column(mainAxisSize: MainAxisSize.min, children: [
        Notice(s.error!, tone: Tone.bad, title: 'Cannot reach StockMatrix'),
        FilledButton(onPressed: s.start, child: const Text('Try again')),
      ])))));
    }
    final me = s.me;
    if (me == null) return const SignInScreen();
    if (!me.consent) return const ConsentScreen();
    return const Shell();
  }
}
