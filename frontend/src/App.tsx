import { NavLink, Route, Routes } from "react-router-dom";
import { Icon } from "./components/Icon";
import { Editor } from "./pages/Editor";
import { Jobs } from "./pages/Jobs";
import { ModelSettingsPage } from "./pages/ModelSettingsPage";
import { Upload } from "./pages/Upload";
import { VideoDetailsPage } from "./pages/VideoDetailsPage";

const link = ({ isActive }: { isActive: boolean }) =>
  `flex shrink-0 items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium transition ${
    isActive ? "bg-white/12 text-white" : "text-slate-300 hover:bg-white/8 hover:text-white"}`;

export default function App() {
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
            <NavLink to="/settings/models" className={link}><Icon name="settings" className="h-4 w-4" />Cài đặt</NavLink>
          </div>
          <span className="hidden items-center gap-2 text-xs text-slate-400 xl:flex">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" /> Không gian làm việc local
          </span>
        </nav>
      </header>
      <main className="mx-auto max-w-[1600px] px-4 py-6 sm:px-7 sm:py-9">
        <Routes>
          <Route path="/" element={<Upload />} />
          <Route path="/jobs" element={<Jobs />} />
          <Route path="/jobs/:id" element={<Editor />} />
          <Route path="/jobs/:id/details" element={<VideoDetailsPage />} />
          <Route path="/settings/models" element={<ModelSettingsPage />} />
        </Routes>
      </main>
    </div>
  );
}
