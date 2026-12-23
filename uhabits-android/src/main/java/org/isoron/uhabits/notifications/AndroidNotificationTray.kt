/*
 * Copyright (C) 2016-2025 Álinson Santos Xavier <git@axavier.org>
 *
 * This file is part of Loop Habit Tracker.
 *
 * Loop Habit Tracker is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by the
 * Free Software Foundation, either version 3 of the License, or (at your
 * option) any later version.
 *
 * Loop Habit Tracker is distributed in the hope that it will be useful, but
 * WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY
 * or FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for
 * more details.
 *
 * You should have received a copy of the GNU General Public License along
 * with this program. If not, see <http://www.gnu.org/licenses/>.
 */

package org.isoron.uhabits.notifications

import android.annotation.SuppressLint
import android.app.Activity
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.graphics.BitmapFactory.decodeResource
import android.util.Log
import android.widget.RemoteViews
import androidx.core.app.NotificationCompat.Action
import androidx.core.app.NotificationCompat.Builder
import androidx.core.app.NotificationCompat.DecoratedCustomViewStyle
import androidx.core.app.NotificationCompat.WearableExtender
import androidx.core.app.NotificationManagerCompat
import me.tatarka.inject.annotations.Inject
import org.isoron.platform.time.LocalDate
import org.isoron.uhabits.R
import org.isoron.uhabits.core.AppScope
import org.isoron.uhabits.core.models.Habit
import org.isoron.uhabits.core.models.stepEntry
import org.isoron.uhabits.core.preferences.Preferences
import org.isoron.uhabits.core.ui.NotificationTray
import org.isoron.uhabits.inject.AppContext
import org.isoron.uhabits.intents.PendingIntentFactory
import org.isoron.uhabits.xrntap.NumberFlick

@Inject
@AppScope
class AndroidNotificationTray(
    @AppContext private val context: Context,
    private val pendingIntents: PendingIntentFactory,
    private val preferences: Preferences,
    private val ringtoneManager: RingtoneManager
) : NotificationTray.SystemTray {
    private var active = HashSet<Int>()

    override fun log(msg: String) {
        Log.d("AndroidNotificationTray", msg)
    }

    override fun removeNotification(notificationId: Int) {
        val manager = NotificationManagerCompat.from(context)
        manager.cancel(notificationId)
        active.remove(notificationId)
    }

    // xrnloop: without POST_NOTIFICATIONS, notify() is dropped by the system and throws nothing,
    // so there is nothing to check here; the list and the welcome screen ask for it.
    @SuppressLint("MissingPermission")
    override fun showNotification(
        habit: Habit,
        notificationId: Int,
        date: LocalDate,
        reminderTime: Long
    ) {
        val notificationManager = NotificationManagerCompat.from(context)
        val notification = buildNotification(habit, reminderTime, date)
        createAndroidNotificationChannel(context)
        try {
            notificationManager.notify(notificationId, notification)
        } catch (e: RuntimeException) {
            // Some Xiaomi phones produce a RuntimeException if custom notification sounds are used.
            Log.i(
                "AndroidNotificationTray",
                "Failed to show notification. Retrying without sound."
            )
            val n = buildNotification(
                habit,
                reminderTime,
                date,
                disableSound = true
            )
            notificationManager.notify(notificationId, n)
        }
        active.add(notificationId)
    }

    fun buildNotification(
        habit: Habit,
        reminderTime: Long,
        date: LocalDate,
        disableSound: Boolean = false
    ): Notification {
        val addRepetitionAction = Action(
            R.drawable.ic_action_check,
            context.getString(R.string.yes),
            pendingIntents.addCheckmark(habit, date)
        )

        val removeRepetitionAction = Action(
            R.drawable.ic_action_cancel,
            context.getString(R.string.no),
            pendingIntents.removeRepetition(habit, date)
        )

        val enterAction = Action(
            R.drawable.ic_action_check,
            context.getString(R.string.enter),
            pendingIntents.showNumberPicker(habit, date)
        )

        val wearableBg = decodeResource(context.resources, R.drawable.stripe)

        // Even though the set of actions is the same on the phone and
        // on the watch, Pebble requires us to add them to the
        // WearableExtender.
        val wearableExtender = WearableExtender().setBackground(wearableBg)

        val question = habit.question.ifBlank { context.getString(R.string.default_reminder_question) }
        val builder = Builder(context, REMINDERS_CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(habit.name)
            .setContentText(question)
            .setContentIntent(pendingIntents.showHabit(habit))
            .setDeleteIntent(pendingIntents.dismissNotification(habit))
            .setSound(null)
            .setWhen(reminderTime)
            .setShowWhen(true)
            .setOngoing(preferences.shouldMakeNotificationsSticky())

        if (habit.isNumerical) {
            // xrnloop: one step without opening anything, "+1" or "+0.25" (XRNLOOP.md)
            val stepAction = Action(
                R.drawable.ic_action_check,
                "+" + NumberFlick.stepLabel(habit.stepEntry()),
                pendingIntents.addStep(habit, date)
            )
            wearableExtender.addAction(stepAction).addAction(enterAction)
            builder.addAction(stepAction).addAction(enterAction)
        } else {
            // xrnloop: and Skip (XRNLOOP.md)
            val skipAction = Action(
                R.drawable.ic_action_cancel,
                context.getString(R.string.skip_day),
                pendingIntents.skip(habit, date)
            )
            wearableExtender
                .addAction(addRepetitionAction)
                .addAction(removeRepetitionAction)
                .addAction(skipAction)
            builder
                .addAction(addRepetitionAction)
                .addAction(removeRepetitionAction)
                .addAction(skipAction)
        }

        if (!disableSound) {
            builder.setSound(ringtoneManager.getURI())
        }

        // xrnloop: last. Android shows three buttons, which Yes, No and Skip fill, so there Snooze
        // stands beside the question. Where a phone leaves that layout out, only Snooze is missing.
        val snooze = pendingIntents.snoozeNotification(habit)
        val snoozeAction = Action(R.drawable.ic_action_snooze, context.getString(R.string.snooze), snooze)
        wearableExtender.addAction(snoozeAction)
        if (habit.isNumerical) {
            builder.addAction(snoozeAction)
        } else {
            val body = RemoteViews(context.packageName, R.layout.xrnreminder).apply {
                setTextViewText(R.id.xrnreminderTitle, habit.name)
                setTextViewText(R.id.xrnreminderText, question)
                setOnClickPendingIntent(R.id.xrnreminderSnooze, snooze)
            }
            builder.setStyle(DecoratedCustomViewStyle()).setCustomBigContentView(body)
        }

        builder.extend(wearableExtender)
        return builder.build()
    }

    companion object {
        private const val REMINDERS_CHANNEL_ID = "REMINDERS"
        fun createAndroidNotificationChannel(context: Context) {
            val notificationManager = context.getSystemService(Activity.NOTIFICATION_SERVICE)
                as NotificationManager
            val channel = NotificationChannel(
                REMINDERS_CHANNEL_ID,
                context.resources.getString(R.string.reminder),
                NotificationManager.IMPORTANCE_DEFAULT
            )
            notificationManager.createNotificationChannel(channel)
        }
    }
}
