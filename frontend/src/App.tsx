import { useCallback, useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router-dom";
import { ApiError, api, type AuthUser } from "./api/client";
import { Icon } from "./components/Icon";
import { Editor } from "./pages/Editor";
import { Jobs } from "./pages/Jobs";
import { Login } from "./pages/Login";
import { ModelSettingsPage } from "./pages/ModelSettingsPage";
import { DialectSettingsPage } from "./pages/DialectSettingsPage";
import { DouyinPage } from "./pages/DouyinPage";
import { Upload } from "./pages/Upload";
import { VideoDetailsPage } from "./pages/VideoDetailsPage";

const link = ({ isActive }: { isActive: boolean }) =>
  `flex shrink-0 items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium transition ${
    isActive ? "bg-white/12 text-white" : "text-slate-300 hover:bg-white/8 hover:text-white"}`;

export default function App() {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);
  const [authError, setAuthError] = useState("");

  const checkSession = useCallback(async () => {
    setLoading(true);
    setAuthError("");
    try {
      setUser(await api.getCurrentUser());
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        setUser(null);
      } else {
        setAuthError(error instanceof Error ? error.message : "Không kiểm tra được phiên đăng nhập.");
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void checkSession();
  }, [checkSession]);

  async function signIn(username: string, password: string) {
    setUser(await api.login(username, password));
    setAuthError("");
  }

  async function signOut() {
    try {
      await api.logout();
      setUser(null);
      setAuthError("");
    } catch (error) {
      setAuthError(error instanceof Error ? error.message : "Không đăng xuất được.");
    }
  }

  if (loading) {
    return <main className="flex min-h-screen items-center justify-center text-sm text-slate-500">Đang kiểm tra đăng nhập...</main>;
  }
  if (authError && !user) {
    return (
      <main className="flex min-h-screen flex-col items-center justify-center gap-4 px-4 text-center">
        <p role="alert" className="text-sm text-rose-700">{authError}</p>
        <button type="button" className="btn-secondary" onClick={() => void checkSession()}>Thử lại</button>
      </main>
    );
  }
  if (!user) return <Login onLogin={signIn} />;

  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-800 bg-[#111b32] text-white">
        <nav aria-label="Điều hướng chính" className="mx-auto flex max-w-[1600px] flex-wrap items-center gap-x-8 gap-y-2 px-4 py-3 sm:px-7">
          <div className="flex items-center gap-3 pr-2">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-500 text-white shadow-lg shadow-indigo-950/30">
              <Icon name="film" className="h-5 w-5" />
            </span>
            <span>
              <span className="block text-sm font-bold tracking-tight">Phụ đề Trung → Việt</span>
              <span className="block text-[10px] font-medium tracking-wide text-slate-400">VIDEO WORKSPACE</span>
            </span>
          </div>
          <div className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto">
            <NavLink to="/" end className={link}><Icon name="upload" className="h-4 w-4" />Tải lên</NavLink>
            <NavLink to="/jobs" className={link}><Icon name="library" className="h-4 w-4" />Quản lý video</NavLink>
            <NavLink to="/douyin" className={link}><Icon name="download" className="h-4 w-4" />Douyin / RedNote</NavLink>
            <NavLink to="/settings/models" className={link}><Icon name="settings" className="h-4 w-4" />Cài đặt</NavLink>
          </div>
          <span className="hidden items-center gap-2 text-xs text-slate-400 xl:flex">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" /> Không gian làm việc local
          </span>
          <span className="hidden text-xs text-slate-300 sm:inline">{user.username}</span>
          <button type="button" className="btn-secondary px-3 py-2 text-xs" onClick={() => void signOut()}>
            Đăng xuất
          </button>
        </nav>
      </header>
      {authError && <p role="alert" className="mx-auto mt-3 max-w-[1600px] px-4 text-sm text-rose-700">{authError}</p>}
      <main className="mx-auto max-w-[1600px] px-4 py-6 sm:px-7 sm:py-9">
        <Routes>
          <Route path="/" element={<Upload />} />
          <Route path="/jobs" element={<Jobs />} />
          <Route path="/douyin" element={<DouyinPage />} />
          <Route path="/jobs/:id" element={<Editor />} />
          <Route path="/jobs/:id/details" element={<VideoDetailsPage />} />
          <Route path="/settings/models" element={<ModelSettingsPage />} />
          <Route path="/settings/dialects" element={<DialectSettingsPage />} />
        </Routes>
      </main>
    </div>
  );
}
