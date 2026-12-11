import 'package:flutter/widgets.dart';
import 'api.dart';
import 'session.dart';

/// Makes the Session available to every screen: SessionScope.of(context).
class SessionScope extends InheritedNotifier<Session> {
  const SessionScope({super.key, required Session session, required super.child}) : super(notifier: session);
  static Session of(BuildContext context) => context.dependOnInheritedWidgetOfExactType<SessionScope>()!.notifier!;
  static Api apiOf(BuildContext context) => of(context).api;
}
