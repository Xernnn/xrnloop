package org.isoron.uhabits.xrnlook

import android.app.Activity
import android.app.Application
import android.content.Context
import android.graphics.Typeface
import android.graphics.fonts.Font
import android.graphics.fonts.FontFamily
import android.graphics.fonts.FontStyle
import android.os.Build
import android.os.Bundle
import android.util.AttributeSet
import android.view.LayoutInflater
import android.view.View
import android.widget.TextView
import androidx.annotation.FontRes
import androidx.annotation.RequiresApi
import androidx.appcompat.app.AppCompatActivity
import org.isoron.uhabits.R

/**
 * xrnloop: the xrn apps' numbers are handwritten and their words are MiSans. The numbers are a font of
 * their own, xrn_hand.ttf, asked first; MiSans, as Xiaomi made it, stands behind it for everything else.
 * Its licence allows no changed copy, so never merge the two files. Android keeps a comma, full stop or
 * colon in the font of the character before it: handwritten after a figure, MiSans after a word.
 */
object XrnFonts {
    /** For text Loop paints on a canvas (charts, the list's day header). */
    fun regular(context: Context): Typeface =
        if (Build.VERSION.SDK_INT >= 29) of(context, 400) else context.resources.getFont(R.font.xrn_misans_regular)

    fun bold(context: Context): Typeface =
        if (Build.VERSION.SDK_INT >= 29) of(context, 700) else context.resources.getFont(R.font.xrn_misans_semibold)

    /** The weights of font/xrn_misans.xml: 700 is MiSans Semibold and 800 is MiSans Bold. */
    @RequiresApi(29)
    fun of(context: Context, weight: Int): Typeface {
        val whole = family ?: chain(context.applicationContext ?: context).also { family = it }
        return Typeface.create(whole, weight, false)
    }

    @Volatile
    private var family: Typeface? = null

    @RequiresApi(29)
    private fun chain(context: Context): Typeface {
        fun font(@FontRes id: Int, weight: Int, wght: Int) =
            Font.Builder(context.resources, id).setFontVariationSettings("'wght' $wght").setWeight(weight).build()
        val numbers = FontFamily.Builder(font(R.font.xrn_hand, 400, 330))
            .addFont(font(R.font.xrn_hand, 700, 520))
            .addFont(font(R.font.xrn_hand, 800, 630))
        val words = FontFamily.Builder(font(R.font.xrn_misans_regular, 400, 330))
            .addFont(font(R.font.xrn_misans_semibold, 700, 520))
            .addFont(font(R.font.xrn_misans_vf, 800, 630))
        return Typeface.CustomFallbackBuilder(numbers.build())
            .addCustomFallback(words.build())
            .setStyle(FontStyle(400, FontStyle.FONT_SLANT_UPRIGHT))
            .setSystemFallback("sans-serif")
            .build()
    }
}

/**
 * The same for the text in layouts, whose theme names font/xrn_misans: a font resource can't have a
 * second font behind it, so each text gets it as it is inflated. Text in a system font (the icons and the
 * number buttons set their own later) is left alone; only Android 14 can tell the two apart.
 */
class XrnFontsInLayouts : Application.ActivityLifecycleCallbacks {
    override fun onActivityPreCreated(activity: Activity, savedInstanceState: Bundle?) {
        if (Build.VERSION.SDK_INT < 34 || activity !is AppCompatActivity || activity.layoutInflater.factory2 != null) return
        activity.layoutInflater.factory2 = object : LayoutInflater.Factory2 {
            override fun onCreateView(parent: View?, name: String, context: Context, attrs: AttributeSet): View? =
                activity.delegate.createView(parent, name, context, attrs)?.also(::handwrite)

            override fun onCreateView(name: String, context: Context, attrs: AttributeSet) = onCreateView(null, name, context, attrs)
        }
    }

    override fun onActivityCreated(activity: Activity, savedInstanceState: Bundle?) = Unit
    override fun onActivityStarted(activity: Activity) = Unit
    override fun onActivityResumed(activity: Activity) = Unit
    override fun onActivityPaused(activity: Activity) = Unit
    override fun onActivityStopped(activity: Activity) = Unit
    override fun onActivitySaveInstanceState(activity: Activity, outState: Bundle) = Unit
    override fun onActivityDestroyed(activity: Activity) = Unit
}

@RequiresApi(34)
internal fun handwrite(view: View) {
    val font = (view as? TextView)?.typeface ?: return
    if (font.systemFontFamilyName != null) return
    // Named by file, a weight is MiSans's own number for it: 520 is Semibold and 630 is Bold.
    val weight = when {
        font.weight >= 800 || font.weight in 600..699 -> 800
        font.weight >= 500 -> 700
        else -> 400
    }
    view.typeface = XrnFonts.of(view.context, weight)
}
