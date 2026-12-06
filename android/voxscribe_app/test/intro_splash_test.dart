import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voxscribe_app/app/intro_splash.dart';

var _starts = 0;

class _Counter extends StatefulWidget {
  const _Counter();

  @override
  State<_Counter> createState() => _CounterState();
}

class _CounterState extends State<_Counter> {
  @override
  void initState() {
    super.initState();
    _starts++;
  }

  @override
  Widget build(BuildContext context) => const SizedBox.expand();
}

void main() {
  testWidgets('the app underneath starts once, not again when the splash ends',
      (tester) async {
    _starts = 0;
    await tester.pumpWidget(
      const MaterialApp(home: IntroSplash(child: _Counter())),
    );
    // Through the whole animation, past the point the app is mounted and
    // past the end where the splash steps aside.
    for (var i = 0; i < 40; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
    await tester.pumpAndSettle();
    expect(find.byType(_Counter), findsOneWidget);
    expect(_starts, 1);
  });
}
