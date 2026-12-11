import 'package:flutter/material.dart';
import '../core/scope.dart';
import '../widgets/common.dart';
import '../widgets/stock_search.dart';
import 'stock.dart';

/// Research tab: search for a stock, or pick a popular one. The analysis opens as its own page.
class ResearchScreen extends StatelessWidget {
  const ResearchScreen({super.key});
  @override
  Widget build(BuildContext context) {
    final me = SessionScope.of(context).me!;
    return SafeArea(
      child: ListView(padding: const EdgeInsets.all(16), children: [
        Text('Stock Research', style: Theme.of(context).textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w800)),
        const SizedBox(height: 12),
        StockSearch(hint: 'Search e.g. Tata Motors or NTPC', onPick: (s) => openStock(context, s)),
        const SizedBox(height: 16),
        if (me.popular.isNotEmpty) ...[
          const Sub('Popular'),
          const SizedBox(height: 8),
          Wrap(spacing: 8, runSpacing: 8, children: [for (final s in me.popular) ActionChip(label: Text(s), onPressed: () => openStock(context, s))]),
          const SizedBox(height: 16),
        ],
        if (me.readGuide != null && me.readGuide!.length >= 6)
          AppCard(title: 'How to read a call', child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('${me.readGuide![0]}: ${me.readGuide![1]}'), const SizedBox(height: 4),
            Text('${me.readGuide![2]}: ${me.readGuide![3]}'), const SizedBox(height: 4),
            Text('${me.readGuide![4]}: ${me.readGuide![5]}'),
          ])),
      ]),
    );
  }
}
