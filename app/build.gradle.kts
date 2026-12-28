import com.google.gms.googleservices.GoogleServicesPlugin.MissingGoogleServicesStrategy
import com.google.gms.googleservices.GoogleServicesTask
import java.net.URI
import java.net.URISyntaxException
import java.util.Properties

plugins {
    alias(libs.plugins.google.services)
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.ksp)
    alias(libs.plugins.hilt)
    alias(libs.plugins.kotlin.serialization)
}

val debugApiBaseUrl = providers.gradleProperty("debugApiBaseUrl")
    .orElse("http://10.0.2.2:8000/api/v1/")
val releaseApiBaseUrl = providers.gradleProperty("releaseApiBaseUrl").getOrElse("").trim()

/** Returns what is wrong with the release server address, or null if it can be used. */
fun releaseUrlProblem(url: String): String? {
    val uri = try {
        URI(url)
    } catch (_: URISyntaxException) {
        null
    }
    val problem = when {
        !url.startsWith("https://") -> "must start with https://"
        uri?.host == null -> "is not a valid address"
        uri.host.lowercase() in setOf("example.invalid", "localhost", "127.0.0.1", "10.0.2.2") ->
            "must point to a public server, not ${uri.host}"
        // Retrofit rejects a base URL without the final slash when the app starts.
        !url.endsWith("/") || uri.rawQuery != null || uri.rawFragment != null -> "must be a path that ends with /"
        else -> return null
    }
    return "releaseApiBaseUrl $problem. Current value: \"$url\""
}

// Signing values stay in local.properties, which Git ignores. Reading the file through a provider
// lets the configuration cache notice every change to it.
val localProperties = Properties().apply {
    providers.fileContents(rootProject.layout.projectDirectory.file("local.properties")).asText.orNull
        ?.let { load(it.reader()) }
}
val signingKeys = listOf("releaseStoreFile", "releaseStorePassword", "releaseKeyAlias")
val missingSigningKeys = signingKeys.filter { localProperties.getProperty(it).isNullOrBlank() }
val releaseStoreFile = localProperties.getProperty("releaseStoreFile")?.trim()?.takeIf { it.isNotEmpty() }
    ?.let(rootProject::file)
// Messages name the key only. Values must not reach the build output.
val signingProblem = when {
    missingSigningKeys.size == signingKeys.size -> null
    missingSigningKeys.isNotEmpty() ->
        "Release signing is incomplete. Missing in local.properties: ${missingSigningKeys.joinToString()}"
    releaseStoreFile?.isFile != true ->
        "releaseStoreFile in local.properties does not point to an existing file. Write Windows paths with /"
    else -> null
}

android {
    namespace = "com.nhom21.english_learning_app"
    compileSdk {
        version = release(37)
    }

    defaultConfig {
        applicationId = "com.nhom21.english_learning_app"
        minSdk = 24
        targetSdk = 37
        versionCode = 3
        versionName = "1.0.1"
        buildConfigField("String", "ADMIN_EMAIL", "\"daonhat1712@gmail.com\"")

        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    signingConfigs {
        if (missingSigningKeys.isEmpty() && signingProblem == null) {
            create("release") {
                storeFile = releaseStoreFile
                storePassword = localProperties.getProperty("releaseStorePassword")
                keyAlias = localProperties.getProperty("releaseKeyAlias").trim()
                // A PKCS12 keystore has a single password for the store and its keys.
                keyPassword = storePassword
            }
        }
    }

    buildTypes {
        debug {
            buildConfigField("String", "BASE_URL", "\"${debugApiBaseUrl.get()}\"")
        }
        release {
            optimization {
                enable = true
            }
            buildConfigField("String", "BASE_URL", "\"$releaseApiBaseUrl\"")
            // Null without a keystore: the APK is then unsigned, never signed with the debug key.
            signingConfig = signingConfigs.findByName("release")
        }
    }
    compileOptions {
        isCoreLibraryDesugaringEnabled = true
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
}

// Wrong release settings stop release builds only, so they are checked in a task, not here.
val checkReleaseConfig = tasks.register("checkReleaseConfig") {
    description = "Checks the release server address and the signing settings."
    val problems = listOfNotNull(releaseUrlProblem(releaseApiBaseUrl), signingProblem)
    val unsigned = missingSigningKeys.size == signingKeys.size
    doLast {
        if (problems.isNotEmpty()) throw GradleException(problems.joinToString("\n"))
        if (unsigned) logger.warn("WARNING: no signing settings in local.properties, the release APK will be unsigned.")
    }
}
tasks.named { it == "preReleaseBuild" }.configureEach { dependsOn(checkReleaseConfig) }

// Allow local debug builds without Firebase Messaging configuration.
androidComponents {
    onVariants(selector().withBuildType("debug")) { variant ->
        val variantName = variant.name.replaceFirstChar(Char::uppercaseChar)
        tasks.named<GoogleServicesTask>("process${variantName}GoogleServices") {
            missingGoogleServicesStrategy.set(MissingGoogleServicesStrategy.WARN)
        }
    }
}

dependencies {
    coreLibraryDesugaring(libs.desugar.jdk.libs)
    implementation(platform(libs.firebase.bom))
    implementation(libs.firebase.messaging)
    implementation(libs.androidx.work.runtime)
    implementation(libs.androidx.hilt.work)
    ksp(libs.androidx.hilt.compiler)
    implementation("androidx.navigation:navigation-compose:2.10.1")
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.compose.material3)
    implementation("androidx.compose.material:material-icons-extended")
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.ui.graphics)
    implementation(libs.androidx.compose.ui.tooling.preview)
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    // lifecycle-runtime-compose: required for collectAsStateWithLifecycle (added for LoginViewModel wiring)
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.11.0")
    // Hilt
    implementation(libs.hilt.android)
    ksp(libs.hilt.compiler)
    implementation(libs.hilt.navigation.compose)
    // Retrofit + OkHttp
    implementation(libs.retrofit)
    implementation(libs.retrofit.converter.kotlinx.serialization)
    implementation(libs.okhttp.logging.interceptor)
    // Kotlinx
    implementation(libs.kotlinx.serialization.json)
    implementation(libs.kotlinx.coroutines.android)
    // DataStore
    implementation(libs.datastore.preferences)
    implementation(libs.commonmark)
    // Test
    testImplementation(libs.junit)
    testImplementation(libs.okhttp.mockwebserver)
    testImplementation(libs.kotlinx.coroutines.test)
    androidTestImplementation(platform(libs.androidx.compose.bom))
    androidTestImplementation(libs.androidx.compose.ui.test.junit4)
    androidTestImplementation(libs.androidx.espresso.core)
    androidTestImplementation(libs.androidx.junit)
    debugImplementation(libs.androidx.compose.ui.test.manifest)
    debugImplementation(libs.androidx.compose.ui.tooling)
}
