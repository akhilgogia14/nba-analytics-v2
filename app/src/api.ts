import type { History } from './lib/history.ts'
import type { GameInfo } from './lib/selection.ts'
import type {
  FormResult, GameDetail, GameType, LogGame, Meetings, PlayerOption, Recent, LeagueAverages, NextGame, Roster, DefenseLine, PlayerContext, PlayerContextGame, Season, Slate, Team, TeamContext, TeamContextGame, TeamDefense, TeamFormResult, TeamGame, TeamMeetings, TeamRanking,
} from './types.ts'

async function getJson<T>(url: string): Promise<T> {
  const res = await fetch(url)
  const body = await res.json().catch(() => null)
  if (!res.ok) throw new Error(body?.error ?? `Request failed (HTTP ${res.status})`)
  return body as T
}

export const fetchTeams = (type: GameType) => getJson<Team[]>(`/api/teams?type=${type}`)
export const fetchPlayers = (team: string, type: GameType) =>
  getJson<PlayerOption[]>(`/api/teams/${encodeURIComponent(team)}/players?type=${type}`)
export const fetchForm = (id: string, type: GameType) =>
  getJson<FormResult>(`/api/players/${encodeURIComponent(id)}/form?type=${type}`)
export const fetchSeason = (id: string) => getJson<Season>(`/api/players/${encodeURIComponent(id)}/season`)
export const fetchRecent = (id: string, type: GameType) =>
  getJson<Recent>(`/api/players/${encodeURIComponent(id)}/games?type=${type}`)
export const fetchMeetings = (id: string, type: GameType, opp: string) =>
  getJson<Meetings>(`/api/players/${encodeURIComponent(id)}/meetings?type=${type}&opp=${encodeURIComponent(opp)}`)
export const fetchGameDetail = (id: string, gameId: string) =>
  getJson<GameDetail>(`/api/players/${encodeURIComponent(id)}/game/${encodeURIComponent(gameId)}`)
export const fetchLog = (id: string, type: GameType) =>
  getJson<{ games: LogGame[] }>(`/api/players/${encodeURIComponent(id)}/log?type=${type}`)

// ---- Teams page ----
export const fetchTeamForm = (team: string, type: GameType) =>
  getJson<TeamFormResult>(`/api/teams/${encodeURIComponent(team)}/form?type=${type}`)
export const fetchTeamGames = (team: string, type: GameType) =>
  getJson<{ games: TeamGame[] }>(`/api/teams/${encodeURIComponent(team)}/games?type=${type}`)
export const fetchTeamLog = (team: string, type: GameType) =>
  getJson<{ games: TeamGame[] }>(`/api/teams/${encodeURIComponent(team)}/log?type=${type}`)
export const fetchTeamMeetings = (team: string, type: GameType, opp: string) =>
  getJson<TeamMeetings>(`/api/teams/${encodeURIComponent(team)}/meetings?type=${type}&opp=${encodeURIComponent(opp)}`)
export const fetchRoster = (team: string) => getJson<Roster>(`/api/teams/${encodeURIComponent(team)}/roster`)
export const fetchTeamRanking = (type: GameType) => getJson<TeamRanking>(`/api/league/team-ranking?type=${type}`)
export const fetchLeagueAverages = (type: GameType) => getJson<LeagueAverages>(`/api/league/team-averages?type=${type}`)

// ---- Today's games page ----
export const fetchSlate = (date: string, type: GameType) =>
  getJson<Slate>(`/api/games?date=${encodeURIComponent(date)}&type=${type}`)

export const fetchGame = (id: string) => getJson<GameInfo>(`/api/game/${encodeURIComponent(id)}`)

export const fetchAllPlayers = () => getJson<{ id: string; name: string; team: string }[]>('/api/players')
export const fetchNextGame = (team: string) => getJson<{ next: NextGame | null }>(`/api/teams/${encodeURIComponent(team)}/next-game`)
export const fetchHistory = (id: string, before = '') =>
  getJson<History>(`/api/players/${encodeURIComponent(id)}/history${before ? `?before=${encodeURIComponent(before)}` : ''}`)

// ---- Advanced stats tab (Teams) ----
export const fetchTeamContext = (team: string, type: GameType) =>
  getJson<TeamContext>(`/api/teams/${encodeURIComponent(team)}/context?type=${type}`)
export const fetchTeamDefense = (team: string, type: GameType) =>
  getJson<TeamDefense>(`/api/teams/${encodeURIComponent(team)}/defense?type=${type}`)
export const fetchDefenseLines = (team: string, type: GameType) =>
  getJson<{ lines: DefenseLine[] }>(`/api/teams/${encodeURIComponent(team)}/defense/players?type=${type}`)
export const fetchPlayerContext = (id: string, type: GameType) =>
  getJson<PlayerContext>(`/api/players/${encodeURIComponent(id)}/context?type=${type}`)
export const fetchTeamContextGames = (team: string, type: GameType) =>
  getJson<{ games: TeamContextGame[] }>(`/api/teams/${encodeURIComponent(team)}/context/games?type=${type}`)
export const fetchPlayerContextGames = (id: string, type: GameType) =>
  getJson<{ games: PlayerContextGame[] }>(`/api/players/${encodeURIComponent(id)}/context/games?type=${type}`)
