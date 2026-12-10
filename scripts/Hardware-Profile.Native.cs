using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;

namespace SiliconHandoff.Profile {
    // Windows SDK COM interfaces. Names/slots follow the inherited DXGI and D3D12 interfaces.
    public static class WindowsHardware {
        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        private struct Desc1 {
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 128)] public string Description;
            public uint VendorId, DeviceId, SubSysId, Revision;
            public UIntPtr DedicatedVideoMemory, DedicatedSystemMemory, SharedSystemMemory;
            public uint LuidLow;
            public int LuidHigh;
            public uint Flags;
        }
        [StructLayout(LayoutKind.Sequential)]
        private struct MemoryInfo {
            public ulong Budget, CurrentUsage, AvailableForReservation, CurrentReservation;
        }
        [StructLayout(LayoutKind.Sequential)]
        private struct Architecture1 {
            public uint NodeIndex;
            public int TileBasedRenderer, UMA, CacheCoherentUMA, IsolatedMMU;
        }
        public sealed class Adapter {
            public string Name { get; set; }
            public uint VendorId { get; set; }
            public uint DeviceId { get; set; }
            public uint SubsystemId { get; set; }
            public ulong DedicatedVideoBytes { get; set; }
            public ulong DedicatedSystemBytes { get; set; }
            public ulong SharedSystemLimitBytes { get; set; }
            public ulong? LocalBudgetBytes { get; set; }
            public ulong? NonLocalBudgetBytes { get; set; }
            public bool? Uma { get; set; }
            public string CounterKey { get; set; }
        }
        private static readonly Guid Factory1 = new Guid("770aae78-f26f-4dba-a829-253c83d1b387");
        private static readonly Guid Adapter3 = new Guid("645967a4-1392-4310-a798-8053ce3e93fd");
        private static readonly Guid Device = new Guid("189819f1-1db6-4b57-be54-1821339b85f7");

        [DllImport("dxgi.dll", ExactSpelling = true)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        private static extern int CreateDXGIFactory1(ref Guid riid, out IntPtr factory);
        [DllImport("d3d12.dll", ExactSpelling = true)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        private static extern int D3D12CreateDevice(IntPtr adapter, uint featureLevel, ref Guid riid, out IntPtr device);
        [DllImport("kernel32.dll", ExactSpelling = true)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        [return: MarshalAs(UnmanagedType.Bool)]
        public static extern bool IsProcessorFeaturePresent(uint feature);

        [UnmanagedFunctionPointer(CallingConvention.StdCall)] private delegate int QueryInterface(IntPtr self, ref Guid iid, out IntPtr result);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] private delegate int EnumAdapters1(IntPtr self, uint index, out IntPtr adapter);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] private delegate int GetDesc1(IntPtr self, out Desc1 desc);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] private delegate int QueryMemory(IntPtr self, uint node, int segment, out MemoryInfo info);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] private delegate int CheckArchitecture(IntPtr self, int feature, ref Architecture1 arch, uint bytes);

        private static T Method<T>(IntPtr ptr, int slot) where T : class {
            return (T)(object)Marshal.GetDelegateForFunctionPointer(
                Marshal.ReadIntPtr(Marshal.ReadIntPtr(ptr), slot * IntPtr.Size), typeof(T));
        }
        private static void Release(IntPtr ptr) {
            if (ptr != IntPtr.Zero) Marshal.Release(ptr);
        }
        private static void GetMemory(IntPtr adapter, Adapter result) {
            IntPtr modern;
            var iid = Adapter3;
            if (Method<QueryInterface>(adapter, 0)(adapter, ref iid, out modern) < 0) return;
            try {
                var query = Method<QueryMemory>(modern, 14);
                MemoryInfo info;
                if (query(modern, 0, 0, out info) >= 0) result.LocalBudgetBytes = info.Budget;
                if (query(modern, 0, 1, out info) >= 0) result.NonLocalBudgetBytes = info.Budget;
            } finally { Release(modern); }
        }
        private static bool? IsUma(IntPtr adapter) {
            IntPtr device = IntPtr.Zero;
            try {
                var iid = Device;
                if (D3D12CreateDevice(adapter, 0xb000, ref iid, out device) < 0) return null;
                var arch = new Architecture1();
                const int architecture1Feature = 16;
                return Method<CheckArchitecture>(device, 13)(device, architecture1Feature, ref arch,
                    (uint)Marshal.SizeOf(typeof(Architecture1))) >= 0 ? (bool?)(arch.UMA != 0) : null;
            } catch (DllNotFoundException) { return null; }
            catch (EntryPointNotFoundException) { return null; }
            finally { Release(device); }
        }
        public static Adapter[] EnumerateAdapters() {
            IntPtr factory = IntPtr.Zero;
            var iid = Factory1;
            Marshal.ThrowExceptionForHR(CreateDXGIFactory1(ref iid, out factory));
            try {
                var adapters = new List<Adapter>();
                var enumerate = Method<EnumAdapters1>(factory, 12);
                for (uint index = 0; ; index++) {
                    IntPtr adapter;
                    int status = enumerate(factory, index, out adapter);
                    if (status == unchecked((int)0x887a0002)) break; // DXGI_ERROR_NOT_FOUND
                    Marshal.ThrowExceptionForHR(status);
                    try {
                        Desc1 desc;
                        Marshal.ThrowExceptionForHR(Method<GetDesc1>(adapter, 10)(adapter, out desc));
                        if ((desc.Flags & 3) != 0) continue; // remote or software adapter
                        var result = new Adapter {
                            Name = desc.Description, VendorId = desc.VendorId, DeviceId = desc.DeviceId,
                            SubsystemId = desc.SubSysId, DedicatedVideoBytes = desc.DedicatedVideoMemory.ToUInt64(),
                            DedicatedSystemBytes = desc.DedicatedSystemMemory.ToUInt64(),
                            SharedSystemLimitBytes = desc.SharedSystemMemory.ToUInt64(),
                            CounterKey = String.Format(System.Globalization.CultureInfo.InvariantCulture,
                                "luid_0x{0:x8}_0x{1:x8}_phys_0", unchecked((uint)desc.LuidHigh), desc.LuidLow)
                        };
                        result.Uma = IsUma(adapter);
                        GetMemory(adapter, result);
                        adapters.Add(result);
                    } finally { Release(adapter); }
                }
                return adapters.ToArray();
            } finally { Release(factory); }
        }
    }
}
