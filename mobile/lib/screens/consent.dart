import 'package:flutter/material.dart';
import '../core/api.dart';
import '../core/format.dart';
import '../core/scope.dart';
import '../widgets/common.dart';

class ConsentScreen extends StatefulWidget {
  const ConsentScreen({super.key});
  @override
  State<ConsentScreen> createState() => _ConsentScreenState();
}

class _ConsentScreenState extends State<ConsentScreen> {
  String? _err;
  bool _busy = false;

  Future<void> _agree() async {
    setState(() { _busy = true; _err = null; });
    try {
      await SessionScope.of(context).acceptTerms();
    } on ApiError catch (e) {
      if (mounted) setState(() => _err = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = SessionScope.of(context);
    return Scaffold(
      body: SafeArea(
        child: ListView(padding: const EdgeInsets.all(20), children: [
          const SizedBox(height: 16),
          AppCard(title: 'Before you start', child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Text('To run StockMatrix we keep your sign-in name and email, and a record of what you do here: when you visit, which stocks you analyze, and whether you request an AI summary. We use it to keep the service running, plan capacity and see which stocks people look at.'),
            const SizedBox(height: 10),
            const Text('We do not store the average buy price you type, and we never see your password. You can erase your data any time from the Account tab.'),
            const SizedBox(height: 10),
            Sub(s.disclaimerText),
          ])),
          if (_err != null) Notice(_err!, tone: Tone.bad),
          FilledButton(onPressed: _busy ? null : _agree, child: const Text('I agree, continue')),
          const SizedBox(height: 8),
          OutlinedButton(onPressed: _busy ? null : s.signOut, child: const Text('Sign out')),
        ]),
      ),
    );
  }
}
