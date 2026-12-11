import 'package:flutter/material.dart';
import '../core/scope.dart';
import 'account.dart';
import 'market.dart';
import 'research.dart';
import 'watchlist.dart';

/// Bottom navigation. A tab shows only if the server lists it for this account's role.
class Shell extends StatefulWidget {
  const Shell({super.key});
  @override
  State<Shell> createState() => _ShellState();
}

class _ShellState extends State<Shell> {
  int _i = 0;
  @override
  Widget build(BuildContext context) {
    final nav = SessionScope.of(context).me!.nav;
    final tabs = <({String label, IconData icon, Widget page})>[
      if (nav.contains('Stock Research')) (label: 'Research', icon: Icons.search, page: const ResearchScreen()),
      if (nav.contains('Market')) (label: 'Market', icon: Icons.show_chart, page: const MarketScreen()),
      if (nav.contains('Watch List')) (label: 'Watchlist', icon: Icons.star_border, page: const WatchlistScreen()),
      (label: 'Account', icon: Icons.person_outline, page: const AccountScreen()),
    ];
    final i = _i.clamp(0, tabs.length - 1);
    return Scaffold(
      body: IndexedStack(index: i, children: [for (final t in tabs) t.page]),
      bottomNavigationBar: NavigationBar(
        selectedIndex: i,
        onDestinationSelected: (v) => setState(() => _i = v),
        destinations: [for (final t in tabs) NavigationDestination(icon: Icon(t.icon), label: t.label)],
      ),
    );
  }
}
