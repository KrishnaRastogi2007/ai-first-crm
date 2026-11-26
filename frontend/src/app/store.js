import { configureStore, createSlice } from "@reduxjs/toolkit";
const auth = createSlice({
  name: "auth",
  initialState: { user: null },
  reducers: {
    setUser: (s, a) => {
      s.user = a.payload;
    },
  },
});
export const { setUser } = auth.actions;
export const store = configureStore({ reducer: { auth: auth.reducer } });
