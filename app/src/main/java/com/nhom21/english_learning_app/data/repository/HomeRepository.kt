package com.nhom21.english_learning_app.data.repository

import com.nhom21.english_learning_app.core.network.ApiErrorParser
import com.nhom21.english_learning_app.core.network.transportFailure
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiFailure
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.data.remote.api.HomeApi
import com.nhom21.english_learning_app.data.remote.dto.HomeDataDto
import kotlinx.serialization.SerializationException
import retrofit2.HttpException
import java.io.IOException
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Interface for repository fetching Home dashboard summary.
 */
interface HomeRepository {
    suspend fun getHomeData(): ApiResult<HomeDataDto>
}

/**
 * Implementation of [HomeRepository] retrieving home overview from [HomeApi].
 */
@Singleton
class HomeRepositoryImpl @Inject constructor(
    private val homeApi: HomeApi,
    private val errorParser: ApiErrorParser,
) : HomeRepository {

    override suspend fun getHomeData(): ApiResult<HomeDataDto> {
        return try {
            val response = homeApi.getHome()
            val data = response.data
            if (response.status && (data != null)) {
                ApiResult.Success(data)
            } else {
                ApiResult.Failure(
                    response.error?.let { errorParser.fromEnvelope(it, response.message, 200) }
                        ?: transportFailure(SerializationException("Missing home data"))
                )
            }
        } catch (e: HttpException) {
            ApiResult.Failure(errorParser.parse(e))
        } catch (e: IOException) {
            ApiResult.Failure(transportFailure(e))
        } catch (e: SerializationException) {
            ApiResult.Failure(transportFailure(e))
        }
    }
}
