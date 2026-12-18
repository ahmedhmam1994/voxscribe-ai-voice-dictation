import 'package:flutter/material.dart';
import 'package:voxscribe_app/app/theme/vox_colors.dart';

/// The taps that get past Android's "Restricted setting" block on the
/// Accessibility switch, as a numbered list with the current one marked.
class RestrictedSteps extends StatelessWidget {
  const RestrictedSteps({required this.current, super.key});

  /// Index into [steps] of the tap the user is on.
  final int current;

  /// Screenshots of what Android shows, by step: the block itself, and the
  /// App info menu item that lifts it.
  static const shots = {
    1: (
      'assets/setup/restricted-denied.webp',
      'Screenshot of the Android warning that VoxScribe was denied access',
    ),
    2: (
      'assets/setup/restricted-allow.webp',
      'Screenshot of App info with the three dots menu open',
    ),
  };

  /// The block's screenshot goes with the first tap, so the user knows it
  /// when it comes; the menu's goes with the App info tap.
  bool _showsShot(int i) => i == 1 ? current <= 1 : i == current;

  static const steps = [
    'Tap Open accessibility settings. Find VoxScribe (it can be under '
        'Downloaded apps or Installed apps) and tap it.',
    'If Android says Restricted setting or App was denied access, tap OK '
        '(or Close) and come back here.',
    'Tap Open App info, then the three dots at the top right, then Allow '
        'restricted settings.',
    'Come back, tap Open accessibility settings again and turn VoxScribe on.',
  ];

  @override
  Widget build(BuildContext context) {
    final c = context.vox;
    final theme = Theme.of(context).textTheme;
    return Column(
      children: [
        for (var i = 0; i < steps.length; i++) ...[
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Container(
                  width: 24,
                  height: 24,
                  alignment: Alignment.center,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    color: i == current
                        ? c.accent
                        : c.muted.withValues(alpha: 0.18),
                  ),
                  child: Text(
                    '${i + 1}',
                    style: TextStyle(
                      fontSize: 13,
                      fontWeight: FontWeight.w700,
                      color: i == current ? c.onAccent : c.muted,
                    ),
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: Text(
                    steps[i],
                    style: theme.bodyMedium?.copyWith(
                      color: i == current ? c.text : c.muted,
                      fontWeight: i == current ? FontWeight.w600 : null,
                      height: 1.35,
                    ),
                  ),
                ),
              ],
            ),
          ),
          if (shots[i] != null && _showsShot(i))
            Padding(
              padding: const EdgeInsets.only(left: 34, bottom: 12),
              child: Align(
                alignment: AlignmentDirectional.centerStart,
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 260),
                  child: DecoratedBox(
                    decoration: BoxDecoration(
                      borderRadius: BorderRadius.circular(10),
                      border: Border.all(color: c.muted.withValues(alpha: 0.3)),
                    ),
                    child: ClipRRect(
                      borderRadius: BorderRadius.circular(10),
                      child: Image.asset(
                        shots[i]!.$1,
                        semanticLabel: shots[i]!.$2,
                        errorBuilder: (_, _, _) => const SizedBox.shrink(),
                      ),
                    ),
                  ),
                ),
              ),
            ),
        ],
      ],
    );
  }
}
