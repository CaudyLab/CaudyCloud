package com.caudylab.caudyclood

import android.content.ContentResolver
import android.database.ContentObserver
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.MediaStore
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.EventChannel

class MainActivity : FlutterActivity() {
    private val channelName = "com.caudylab.caudyclood/gallery_changes"
    private val mainHandler = Handler(Looper.getMainLooper())
    private var eventSink: EventChannel.EventSink? = null
    private var galleryObserver: ContentObserver? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        EventChannel(flutterEngine.dartExecutor.binaryMessenger, channelName)
            .setStreamHandler(object : EventChannel.StreamHandler {
                override fun onListen(arguments: Any?, events: EventChannel.EventSink) {
                    eventSink = events
                    registerGalleryObserver()
                }

                override fun onCancel(arguments: Any?) {
                    unregisterGalleryObserver()
                    eventSink = null
                }
            })
    }

    /** Notifie Flutter dès qu'une photo ou une vidéo est ajoutée/supprimée. */
    private fun registerGalleryObserver() {
        if (galleryObserver != null) return
        val observer = object : ContentObserver(mainHandler) {
            override fun onChange(selfChange: Boolean) {
                super.onChange(selfChange)
                notifyFlutter()
            }

            override fun onChange(selfChange: Boolean, uri: Uri?) {
                super.onChange(selfChange, uri)
                notifyFlutter()
            }
        }
        val resolver: ContentResolver = contentResolver
        resolver.registerContentObserver(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, true, observer)
        resolver.registerContentObserver(MediaStore.Video.Media.EXTERNAL_CONTENT_URI, true, observer)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            resolver.registerContentObserver(MediaStore.Images.Media.INTERNAL_CONTENT_URI, true, observer)
            resolver.registerContentObserver(MediaStore.Video.Media.INTERNAL_CONTENT_URI, true, observer)
        }
        galleryObserver = observer
    }

    private fun unregisterGalleryObserver() {
        galleryObserver?.let { contentResolver.unregisterContentObserver(it) }
        galleryObserver = null
    }

    private fun notifyFlutter() {
        mainHandler.post { eventSink?.success(System.currentTimeMillis()) }
    }

    override fun onDestroy() {
        unregisterGalleryObserver()
        super.onDestroy()
    }
}
