package com.sunlink.svitgrid.viewmodel

import com.sunlink.svitgrid.data.model.InverterData
import com.sunlink.svitgrid.data.model.InverterStatus
import com.sunlink.svitgrid.data.model.InverterUiState
import com.sunlink.svitgrid.data.model.Result
import com.sunlink.svitgrid.data.model.error
import com.sunlink.svitgrid.data.model.success
import com.sunlink.svitgrid.data.repository.DataRepository
import com.sunlink.svitgrid.network.RetrofitClient
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

/**
 * Stage 84 — 401/403 handling in the ViewModel.
 * The interceptor is the single source of truth for "backend rejected the key";
 * the ViewModel turns that into a clear message without dropping last good data.
 *
 * Repository methods hop to Dispatchers.IO, so like the other ViewModel tests
 * in this project we launch and then wait for the state to settle.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class MainViewModelAuthTest {

    @Before
    fun setUp() {
        Dispatchers.setMain(Dispatchers.Unconfined)
        RetrofitClient.installApiKeyStoreForTesting { "" }
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
        RetrofitClient.installApiKeyStoreForTesting(null)
    }

    private class FailingRepository(private val code: Int) : DataRepository(null) {
        override suspend fun loadInverterData(): Result<Pair<InverterData, InverterStatus>> =
            error(Exception("HTTP $code"))
        override suspend fun loadStatus(): Result<InverterStatus> =
            error(Exception("HTTP $code"))
    }

    private class OkRepository : DataRepository(null) {
        override suspend fun loadInverterData(): Result<Pair<InverterData, InverterStatus>> = success(
            Pair(
                InverterData(pSun = 500f, batterySoc = 80f, connectionStatus = true),
                InverterStatus(online = true, availableRegisters = 4)
            )
        )
        override suspend fun loadStatus(): Result<InverterStatus> =
            success(InverterStatus(online = true, availableRegisters = 4))
    }

    /** First call succeeds, later calls fail — like a key being revoked server-side. */
    private class ThenFailingRepository(private val code: Int) : DataRepository(null) {
        var calls = 0
        override suspend fun loadInverterData(): Result<Pair<InverterData, InverterStatus>> =
            if (calls++ == 0) success(
                Pair(
                    InverterData(pSun = 500f, batterySoc = 80f, connectionStatus = true),
                    InverterStatus(online = true, availableRegisters = 4)
                )
            ) else error(Exception("HTTP $code"))
        override suspend fun loadStatus(): Result<InverterStatus> =
            success(InverterStatus(online = true, availableRegisters = 4))
    }

    /** Simulates what OkHttp does when the server answers 401/403. */
    private fun simulateAuthRejection() {
        RetrofitClient.authInterceptor()!!.markAuthFailureForTesting()
    }

    /** Waits until the state is terminal (Success/Error); `Loading` is skipped. */
    private fun awaitState(vm: MainViewModel): InverterUiState {
        repeat(100) {
            val state = vm.uiState.value
            if (state !is InverterUiState.Loading) return state
            Thread.sleep(20)
        }
        return vm.uiState.value
    }

    @Test
    fun `401 sets authRequired with a clear message and keeps previous data`() = runBlocking {
        RetrofitClient.installApiKeyStoreForTesting { "wrong-key" }
        val vm = MainViewModel(ThenFailingRepository(401))
        vm.loadData()
        val good = awaitState(vm) as InverterUiState.Success
        assertEquals(500f, good.data.pSun)

        simulateAuthRejection()
        vm.loadData() // same VM, now the backend rejects the key
        val state = awaitState(vm) as InverterUiState.Error
        assertTrue(vm.authRequired.value)
        assertEquals(vm.authRequiredMessage, state.message)
        assertFalse("message must not echo the key", state.message.contains("wrong-key"))
        assertFalse("message must not expose HTTP code", state.message.contains("401"))
        // Last good telemetry is preserved for the UI (stale, not zeros).
        assertNotNull(state.data)
        assertEquals(500f, state.data!!.pSun)
        assertTrue(state.stale)
    }

    @Test
    fun `successful load clears authRequired`() = runBlocking {
        RetrofitClient.installApiKeyStoreForTesting { "good" }
        val vm = MainViewModel(OkRepository())
        simulateAuthRejection()
        vm.loadData()
        assertTrue(awaitState(vm) is InverterUiState.Success)
        assertFalse(vm.authRequired.value)
    }

    @Test
    fun `non-auth HTTP error does not set authRequired`() = runBlocking {
        val vm = MainViewModel(FailingRepository(500))
        vm.loadData()
        val state = awaitState(vm) as InverterUiState.Error
        assertFalse(vm.authRequired.value)
        assertTrue(state.message.contains("500"))
    }

    @Test
    fun `onApiKeyChanged clears the flag and resets interceptor counter`() = runBlocking {
        // A non-auth failure keeps the flag raised (only success or key change clears it).
        val vm = MainViewModel(FailingRepository(500))
        simulateAuthRejection()
        vm.loadData()
        val state = awaitState(vm) as InverterUiState.Error
        assertTrue(vm.authRequired.value)
        assertEquals(vm.authRequiredMessage, state.message)

        vm.onApiKeyChanged()
        assertFalse(vm.authRequired.value)
        assertFalse(RetrofitClient.authInterceptor()!!.consumeAuthFailure())
    }

    @Test
    fun `no interceptor installed keeps legacy behaviour`() = runBlocking {
        RetrofitClient.installApiKeyStoreForTesting(null)
        val vm = MainViewModel(FailingRepository(401))
        vm.loadData()
        val state = awaitState(vm) as InverterUiState.Error
        assertFalse("without a store there is no auth signal", vm.authRequired.value)
        assertTrue(state.message.contains("401"))
    }
}
