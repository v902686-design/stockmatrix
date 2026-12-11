import 'package:flutter/material.dart';
import '../core/api.dart';
import '../core/format.dart';
import '../core/json.dart';
import '../core/scope.dart';
import '../widgets/common.dart';

class AccountScreen extends StatefulWidget {
  const AccountScreen({super.key});
  @override
  State<AccountScreen> createState() => _AccountScreenState();
}

class _AccountScreenState extends State<AccountScreen> {
  String? _err;

  Future<void> _erase() async {
    final s = SessionScope.of(context);
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Erase my data?'),
        content: const Text('This removes your account and watchlists and signs you out. Anonymous usage counts stay, without your name or email. It cannot be undone.'),
        actions: [TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Cancel')), TextButton(onPressed: () => Navigator.pop(c, true), child: const Text('Erase'))],
      ),
    );
    if (ok != true) return;
    try {
      await s.api.del('/me');
      await s.signOut();
    } on ApiError catch (e) {
      if (mounted) setState(() => _err = e.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = SessionScope.of(context);
    final me = s.me!;
    final an = asMap(me.usage['analyses']), ai = asMap(me.usage['ai']);
    final aLimit = asNum(an['limit']), iLimit = asNum(ai['limit']);
    return SafeArea(
      child: ListView(padding: const EdgeInsets.all(16), children: [
        Text('My account', style: Theme.of(context).textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w800)),
        const SizedBox(height: 12),
        AppCard(
          title: me.name, sub: '${me.email ?? 'Guest'} · ${me.roleLabel}',
          child: Sub('Signed in with ${me.provider}. Today you have used ${asNum(an['used'])?.toInt() ?? 0}${aLimit != null ? ' of ${aLimit.toInt()}' : ''} analyses'
              '${iLimit != null ? ' and ${asNum(ai['used'])?.toInt() ?? 0} of ${iLimit.toInt()} AI summaries' : ''}.'),
        ),
        OutlinedButton(onPressed: s.signOut, child: const Text('Sign out')),
        const SizedBox(height: 16),
        AppCard(
          title: 'Erase my data', sub: 'Removes your account and watchlists.',
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            if (_err != null) Notice(_err!, tone: Tone.bad),
            OutlinedButton(onPressed: _erase, style: OutlinedButton.styleFrom(foregroundColor: Palette.of(context).bad), child: const Text('Erase my data and sign out')),
          ]),
        ),
        const Notice('Watchlists belong to your account only. The average buy price you type is used for that one analysis and is not stored.', tone: Tone.muted),
        Sub(s.disclaimerText),
      ]),
    );
  }
}
