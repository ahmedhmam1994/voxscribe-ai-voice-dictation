import 'package:voxscribe_app/features/setup/domain/time_left.dart';
import 'package:flutter/material.dart';
import 'package:voxscribe_app/app/theme/vox_colors.dart';
import 'package:voxscribe_app/features/dictation/dictation_controller.dart';
import 'package:voxscribe_app/features/dictation/widgets/hold_to_dictate_button.dart';
import 'package:voxscribe_app/features/setup/domain/setup_status.dart';

/// Dictation inside the app, offered during setup as soon as the microphone
/// is allowed. New users hear and see it work before Android's accessibility
/// and overlay screens, the two steps most of them stopped at.
class TryNowCard extends StatelessWidget {
  const TryNowCard({
    required this.status,
    required this.dictation,
    required this.onHide,
    super.key,
  });

  final SetupStatus status;
  final DictationController dictation;
  final VoidCallback onHide;

  @override
  Widget build(BuildContext context) {
    final c = context.vox;
    final theme = Theme.of(context).textTheme;
    return ListenableBuilder(
      listenable: dictation,
      builder: (context, _) {
        final words = dictation.transcript?.trim() ?? '';
        final worked = words.isNotEmpty;
        final String body;
        if (!status.modelInstalled) {
          body = status.modelDownloading
              ? 'Ready when the speech model finishes '
                    '(${status.modelPercent}%'
                    '${timeLeftSuffix(status.modelSecondsLeft)}). '
                    'Do the next step meanwhile.'
              : 'Ready once the speech model is downloaded.';
        } else if (worked) {
          body =
              'That is how it types in any app. Finish the next steps and '
              'hold the floating button over WhatsApp, Gmail or anything else.';
        } else {
          body =
              'Hold the button below, say a sentence, and let go. This is '
              'how it works in every app once setup is done.';
        }
        return Container(
          margin: const EdgeInsets.only(bottom: 14),
          padding: const EdgeInsets.fromLTRB(16, 14, 12, 12),
          decoration: BoxDecoration(
            color: c.card,
            borderRadius: BorderRadius.circular(16),
            border: Border.all(color: c.accent.withValues(alpha: 0.6)),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Icon(
                    worked ? Icons.check_circle_outline : Icons.mic_none,
                    color: c.accentInk,
                    size: 22,
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      worked ? 'It works' : 'Try it now',
                      style: theme.titleMedium,
                    ),
                  ),
                  TextButton(
                    onPressed: onHide,
                    child: Text('Hide', style: TextStyle(color: c.muted)),
                  ),
                ],
              ),
              Text(
                body,
                style: theme.bodyMedium?.copyWith(color: c.muted, height: 1.4),
              ),
              if (worked) ...[
                const SizedBox(height: 10),
                Container(
                  width: double.infinity,
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: c.background,
                    borderRadius: BorderRadius.circular(12),
                    border: Border.all(color: c.border),
                  ),
                  child: Text(words, style: theme.bodyLarge),
                ),
              ],
              if (dictation.errorMessage case final message?
                  when status.modelInstalled)
                Padding(
                  padding: const EdgeInsets.only(top: 8),
                  child: Text(
                    message,
                    style: theme.bodyMedium?.copyWith(color: c.red),
                  ),
                ),
              if (status.modelInstalled) ...[
                const SizedBox(height: 12),
                HoldToDictateButton(
                  status: dictation.status,
                  levels: dictation.recentLevels,
                  invite: !worked,
                  idleLabel: 'Hold and talk',
                  onHoldStart: dictation.holdStarted,
                  onHoldEnd: dictation.holdReleased,
                ),
              ],
            ],
          ),
        );
      },
    );
  }
}
